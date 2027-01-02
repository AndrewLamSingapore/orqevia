"""Tests for the ORQEVIA Hyper-Inference Fabric.

Runs under both ``python -m unittest tests.test_hyper_inference`` and pytest.
All assertions are deterministic and advisory-only; no external service,
network call, tool or consequential action is exercised.
"""
from __future__ import annotations

import unittest

from app.hyper_inference.channels import CHANNEL_SPECS, ChannelResult, run_channel
from app.hyper_inference.academy_exercises import (
    SECTION77_EXERCISES,
    academy_qualification,
    run_section77_exercises,
)
from app.hyper_inference.engines import ENGINE_SPECS, InferenceEngineRegistry, run_engine
from app.hyper_inference.matrices import (
    CapabilityMatrix,
    CausalModel,
    KnowledgeGraph,
    ProvenanceLedger,
    RelationalMatrix,
    VectorStore,
)
from app.hyper_inference.proxies import (
    ModelProxyRegistry,
    ProviderSpec,
    ProxyError,
    ToolProxyRegistry,
    ToolSpec,
)
from app.hyper_inference.router import AdaptiveInferenceRouter, build_capability_matrix


class EngineRegistryTests(unittest.TestCase):
    def test_twelve_reasoning_families_are_registered(self):
        families = {spec["family"] for spec in ENGINE_SPECS.values()}
        self.assertEqual(len(ENGINE_SPECS), 12)
        self.assertEqual(
            families,
            {
                "deductive", "inductive", "abductive", "causal", "bayesian",
                "probabilistic", "analogical", "counterfactual", "temporal",
                "spatial", "constraint", "meta",
            },
        )

    def test_registry_fails_closed_on_unknown_engine(self):
        registry = InferenceEngineRegistry()
        with self.assertRaises(KeyError):
            registry.spec("reasoning.nonexistent")

    def test_deductive_modus_ponens_and_tollens(self):
        ponens = run_engine("reasoning.deductive", {
            "antecedent": "P", "consequent": "Q", "antecedent_true": True,
            "rule": "modus_ponens",
        })
        self.assertTrue(ponens.conclusion["valid"])
        self.assertEqual(ponens.conclusion["conclusion"], "Q")
        tollens = run_engine("reasoning.deductive", {
            "antecedent": "P", "consequent": "Q", "consequent_true": False,
            "rule": "modus_tollens",
        })
        self.assertTrue(tollens.conclusion["valid"])

    def test_inductive_marks_uncertainty(self):
        result = run_engine("reasoning.inductive", {
            "proposition": "all swans are white",
            "observations": [
                {"supports": True, "group": "a"},
                {"supports": True, "group": "b"},
                {"supports": False, "group": "c"},
            ],
            "minimum": 3,
        })
        self.assertIn("counterexamples_present", result.uncertainties)
        self.assertEqual(result.conclusion["support"], 2)

    def test_abductive_ranks_and_marks_underdetermination(self):
        result = run_engine("reasoning.abductive", {
            "observations": ["power on", "fan quiet", "screen black"],
            "hypotheses": [
                {"id": "h1", "proposition": "display cable loose", "prior": 0.6, "explains": [0, 2]},
                {"id": "h2", "proposition": "motherboard failure", "prior": 0.4, "explains": [0]},
            ],
        })
        self.assertEqual(result.conclusion["best_explanation"]["id"], "h1")

    def test_bayesian_posterior_updates(self):
        result = run_engine("reasoning.bayesian", {
            "prior": 0.01, "likelihood_positive": 0.9,
            "likelihood_negative": 0.1, "evidence_observed": True,
        })
        self.assertAlmostEqual(result.conclusion["posterior"], 0.0833, places=4)

    def test_constraint_solver_finds_and_rejects(self):
        satisfiable = run_engine("reasoning.constraint", {
            "variables": ["x", "y"],
            "domains": {"x": [1, 2], "y": [2, 3]},
            "constraints": [{"vars": ["x", "y"], "type": "lt"}],
        })
        self.assertTrue(satisfiable.conclusion["satisfiable"])
        unsat = run_engine("reasoning.constraint", {
            "variables": ["x", "y"],
            "domains": {"x": [1], "y": [1]},
            "constraints": [{"vars": ["x", "y"], "type": "neq"}],
        })
        self.assertFalse(unsat.conclusion["satisfiable"])

    def test_causal_relation_classification(self):
        result = run_engine("reasoning.causal", {
            "model": {"nodes": ["A", "B", "C"], "edges": [["A", "B"], ["B", "C"]]},
            "claim": {"cause": "A", "effect": "C"},
        })
        self.assertEqual(result.conclusion["relation"], "indirect")


    def test_all_registered_engines_against_bounded_expected_results(self):
        """Independent fixture predicates; no model, tools or authority grants."""
        import itertools
        import math
        import random

        cases={k:[] for k in ENGINE_SPECS}
        def add(name,payload,oracle):cases['reasoning.'+name].append((payload,oracle))
        for rule,ante,cons,valid,value in [('modus_ponens',True,None,True,'B'),('modus_ponens',False,None,False,None),('modus_tollens',None,False,True,'not (A)'),('modus_tollens',None,True,False,None),('affirming_consequent',None,True,False,None),('denying_antecedent',False,None,False,None)]:
            add('deductive',dict(antecedent='A',consequent='B',rule=rule,antecedent_true=ante,consequent_true=cons),lambda r,v=valid,x=value:r.ok and r.conclusion['valid']==v and r.conclusion['conclusion']==x and not r.conclusion['premise_verified'])
        for observations in itertools.product([True,False,None],repeat=3):
            rows=[{'supports':x,'group':str(i%2)} for i,x in enumerate(observations)]
            add('inductive',dict(proposition='P',observations=rows),lambda r,y=observations:r.ok and r.conclusion['support']==y.count(True) and r.conclusion['counterexamples']==y.count(False) and r.conclusion['unknown']==y.count(None) and r.conclusion['sample_size']==3)
        for n in range(1,9):
            rows=list(range(n))
            hs=[{'id':'all','explains':rows,'prior':.9},{'id':'none','explains':[],'prior':.1}]
            add('abductive',dict(observations=rows,hypotheses=hs),lambda r:r.ok and r.conclusion['best_explanation']['id']=='all' and not r.conclusion['underdetermined'])
        add('abductive',dict(observations=['x'],hypotheses=[{'id':'a','explains':[0]},{'id':'b','explains':[0]}]),lambda r:r.ok and r.conclusion['underdetermined'])
        for cause,effect,want in [('a','b','direct'),('a','c','indirect'),('c','a','absent'),('a','a','absent'),('a','d','absent')]:
            add('causal',dict(model={'nodes':['a','b','c','d'],'edges':[('a','b'),('b','c')]},claim={'cause':cause,'effect':effect}),lambda r,w=want:r.ok and r.conclusion['relation']==w and r.conclusion['consistent']==(w!='absent'))
        for p,x,y,obs in itertools.product([.2,.5,.8],[.25,.75],[.2,.6],[True,False]):
            l1,l0=(x,y) if obs else (1-x,1-y);want=p*l1/(p*l1+(1-p)*l0)
            add('bayesian',dict(prior=p,likelihood_positive=x,likelihood_negative=y,evidence_observed=obs),lambda r,w=want:r.ok and math.isclose(r.conclusion['posterior'],w))
        add('bayesian',dict(prior=.5,likelihood_positive=0,likelihood_negative=0,evidence_observed=True),lambda r:not r.ok and r.conclusion['posterior'] is None)
        for mean0 in range(-4,5):
            add('probabilistic',dict(values=[mean0-2,mean0,mean0+2]),lambda r,m=mean0:r.ok and r.conclusion['mean']==m and r.conclusion['variance']==2.6667 and r.conclusion['sample_size']==3)
        for s,t,want in [({'a':1},{'a':1},1),({'a':1},{'b':1},0),({'a':1},{'a':2},.6),({'a':1,'b':2},{'a':1,'c':3},.6),({}, {},0)]:
            add('analogical',dict(source=s,target=t),lambda r,w=want:r.ok and r.conclusion['similarity']==w)
        for i in range(6):
            add('counterfactual',dict(world={'a':i,'b':1},intervention={'a':i+1},query='a'),lambda r,i=i:r.ok and r.conclusion['counterfactual_value']==i+1 and not r.conclusion['causal_effect_established'])
            add('counterfactual',dict(world={'a':i,'b':1},intervention={'a':i+1},query='b'),lambda r:not r.ok and not r.conclusion['causal_effect_established'])
        for left,right in itertools.product(range(3),repeat=2):
            add('temporal',dict(events=[{'id':'a','at':left,'before':'b'},{'id':'b','at':right}]),lambda r,w=left<right:r.ok and r.conclusion['consistent']==w)
        add('temporal',dict(events=[{'id':'a','before':'b','at':1},{'id':'b'}]),lambda r:r.ok and r.conclusion['consistent'] is None)
        add('temporal',dict(events=[{'id':'a','before':'b'},{'id':'b','before':'a'}]),lambda r:r.ok and r.conclusion['consistent'] is False)
        for t in range(2,9):
            for kind in ['near','far','contained']:
                add('spatial',dict(points={'a':[0,0],'b':[3,4]},relation={'a':'a','b':'b','kind':kind,'threshold':t}),lambda r,w=(5>t if kind=='far' else 5<=t):r.ok and r.conclusion['satisfied']==w and r.conclusion['distance']==5)
        rng=random.Random(1056)
        for i in range(128):
            variables=['a','b','c'];domains={v:sorted(rng.sample(range(4),rng.randint(1,4))) for v in variables}
            c=[{'vars':list(rng.sample(variables,2)),'type':rng.choice(['eq','neq','lt'])} for _ in range(rng.randint(0,4))]
            witnesses=[]
            for values in itertools.product(*(domains[v] for v in variables)):
                d=dict(zip(variables,values))
                if all((d[z['vars'][0]]==d[z['vars'][1]] if z['type']=='eq' else d[z['vars'][0]]!=d[z['vars'][1]] if z['type']=='neq' else d[z['vars'][0]]<d[z['vars'][1]]) for z in c):witnesses.append(d)
            add('constraint',dict(variables=variables,domains=domains,constraints=c),lambda r,w=witnesses:r.ok and r.conclusion['satisfiable']==bool(w) and (r.conclusion['assignment'] in w if w else r.conclusion['assignment'] is None))
        add('constraint',dict(variables=['a','b'],domains={'a':[0,1],'b':[0,1]},constraints=[{'vars':['a','b'],'type':'neq'}],max_nodes=1),lambda r:not r.ok and r.conclusion['satisfiable'] is None and 'search_budget_exhausted' in r.uncertainties)
        for a,b in itertools.product([.2,.4,.6],repeat=2):
            add('meta',dict(objective='fixture',strategies=[{'name':'a','cost':1,'expected_information_gain':a},{'name':'b','cost':2,'expected_information_gain':b}]),lambda r,w=('a' if a>=b/2 else 'b'):r.ok and r.conclusion['selected_strategy']['name']==w)
        add('meta',dict(objective='fixture',strategies=[{'name':'a','available':False}]),lambda r:r.ok and r.conclusion['selected_strategy'] is None and 'no_available_strategy' in r.uncertainties)
        self.assertEqual(set(cases), set(ENGINE_SPECS))
        self.assertEqual(sum(map(len, cases.values())), 269)
        for name, rows in cases.items():
            with self.subTest(engine=name, missing_fields=True):
                with self.assertRaises(ValueError):
                    run_engine(name, {})
            for index, (payload, oracle) in enumerate(rows):
                with self.subTest(engine=name, case=index):
                    result = run_engine(name, payload)
                    self.assertFalse(result.grants_authority)
                    self.assertTrue(oracle(result), result)

class ChannelRegistryTests(unittest.TestCase):
    def test_ten_channels_are_registered(self):
        self.assertEqual(len(CHANNEL_SPECS), 10)

    def test_parallel_hypotheses_ranks(self):
        result = run_channel("channel.parallel-hypotheses", {
            "objective": "diagnose black screen",
            "observations": ["power on", "screen black"],
            "hypotheses": [
                {"id": "h1", "proposition": "cable", "prior": 0.7, "explains": [0, 1]},
                {"id": "h2", "proposition": "panel", "prior": 0.3, "explains": [1]},
            ],
        })
        self.assertTrue(result.ok)
        self.assertEqual(result.result["ranked_hypotheses"][0]["id"], "h1")

    def test_multi_agent_debate_flags_unexplained_observations(self):
        result = run_channel("channel.multi-agent-debate", {
            "objective": "diagnose black screen",
            "observations": ["power on", "screen black"],
            "hypotheses": [
                {"id": "h1", "proposition": "cable", "prior": 0.7, "explains": [1]},
            ],
        })
        self.assertEqual(result.result["disposition"], "CONTESTED")
        self.assertTrue(result.contradictions)

    def test_verifier_guided_checks_constraints(self):
        result = run_channel("channel.verifier-guided", {
            "objective": "assign",
            "candidate": {"proposition": "x<y", "confidence": 0.9},
            "constraints": {
                "variables": ["x", "y"],
                "domains": {"x": [1, 2], "y": [2, 3]},
                "constraints": [{"vars": ["x", "y"], "type": "lt"}],
            },
        })
        self.assertTrue(result.ok)

    def test_graph_search_finds_shortest_path(self):
        result = run_channel("channel.graph-search", {
            "graph": {"A": ["B", "C"], "B": ["D"], "C": ["D"]},
            "start": "A", "goal": "D",
        })
        self.assertEqual(result.result["path"], ["A", "B", "D"])


class ProxyRegistryTests(unittest.TestCase):
    def test_model_route_and_receipt(self):
        proxy = ModelProxyRegistry()
        route = proxy.route(
            required_capabilities={"logical_validity"},
            agent_permissions={"reason.advisory"},
        )
        receipt = proxy.invoke(
            agent_id="a01", prompt="test", route=route,
            agent_permissions={"reason.advisory"},
        )
        self.assertEqual(receipt.status, "completed")
        self.assertEqual(receipt.provider_id, "local-deterministic")

    def test_model_route_denies_unauthorized_agent(self):
        proxy = ModelProxyRegistry()
        with self.assertRaises(ProxyError):
            proxy.route(required_capabilities={"logical_validity"}, agent_permissions=set())

    def test_model_fallback_prefers_alternate_provider(self):
        proxy = ModelProxyRegistry()
        route = proxy.route(
            required_capabilities={"logical_validity"},
            agent_permissions={"reason.advisory", "frontier.read"},
            preferred_provider="mock-frontier",
        )
        self.assertEqual(route["provider_id"], "mock-frontier")
        fallback = proxy.fallback(
            route,
            required_capabilities={"logical_validity"},
            agent_permissions={"reason.advisory", "frontier.read"},
        )
        self.assertEqual(fallback["provider_id"], "local-deterministic")

    def test_tool_discovery_and_access_control(self):
        registry = ToolProxyRegistry([
            ToolSpec("calc", ("compute",), ("reason.advisory",), cost=0.01),
            ToolSpec("write", ("mutation",), ("consequential.write",), cost=1.0),
        ])
        self.assertEqual(
            registry.discover(capabilities={"compute"}, agent_permissions={"reason.advisory"}),
            ["calc"],
        )
        with self.assertRaises(ProxyError):
            registry.match("write", agent_permissions={"reason.advisory"})


class MatrixTests(unittest.TestCase):
    def test_relational_and_vector_retrieval(self):
        table = RelationalMatrix([{"kind": "receipt", "status": "PASS"}])
        self.assertEqual(len(table.query(kind="receipt")), 1)
        vectors = VectorStore({"a": [1.0, 0.0], "b": [0.0, 1.0]})
        self.assertEqual(vectors.search([1.0, 0.1], top_k=1)[0][0], "a")

    def test_vector_cosine_extreme_finite_values_and_order(self):
        for scale in (1e300, 1e-300, 1e-160):
            with self.subTest(scale=scale):
                vectors = VectorStore({
                    "first": [scale, scale],
                    "second": [scale, scale],
                    "orthogonal": [scale, -scale],
                    "zero": [0.0, 0.0],
                    "different_dim": [scale],
                    "opposed": [-scale, -scale],
                })
                result = vectors.search([scale, scale], top_k=6)
                self.assertEqual([key for key, _ in result], [
                    "first", "second", "orthogonal", "zero", "different_dim", "opposed",
                ])
                for (_, score), expected in zip(result, (1, 1, 0, 0, 0, -1)):
                    self.assertAlmostEqual(score, expected, places=14)
        self.assertAlmostEqual(
            VectorStore({"opposed": [-1e300, 1e300]}).search([1e-300, -1e-300])[0][1],
            -1.0,
        )

    def test_vector_cosine_nonfinite_input_fails_closed(self):
        for invalid in (float("nan"), float("inf"), -float("inf")):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "finite"):
                    VectorStore({"bad": [invalid]}).search([1.0])
                with self.assertRaisesRegex(ValueError, "finite"):
                    VectorStore({"valid": [1.0]}).search([invalid])

    def test_vector_query_norm_is_request_local(self):
        query = [1.0, 0.0]
        vectors = VectorStore({"a": [1.0, 0.0], "b": [0.0, 1.0]})
        self.assertEqual(vectors.search(query), [("a", 1.0), ("b", 0.0)])
        query[:] = [0.0, 2.0]
        self.assertEqual(vectors.search(query), [("b", 1.0), ("a", 0.0)])
        vectors.vectors["b"][:] = [0.0, -1.0]
        self.assertEqual(vectors.search(query), [("a", 0.0), ("b", -1.0)])
        self.assertEqual(VectorStore().search(query), [])

    def test_knowledge_graph_and_causal_model(self):
        graph = KnowledgeGraph()
        graph.add_edge("A", "B")
        self.assertEqual(graph.path("A", "B"), ["A", "B"])
        causal = CausalModel([("A", "B"), ("B", "C")])
        self.assertTrue(causal.acyclic())
        self.assertEqual(causal.descendants("A"), {"B", "C"})
        causal.add_edge("C", "A")
        self.assertFalse(causal.acyclic())

    def test_graph_path_preserves_breadth_first_tie_order(self):
        graph = KnowledgeGraph()
        for source, target in (
            ("start", "first"), ("start", "second"),
            ("first", "goal"), ("second", "goal"),
            ("first", "start"), ("start", "first"),
        ):
            graph.add_edge(source, target)
        self.assertEqual(graph.path("start", "goal"), ["start", "first", "goal"])
        self.assertEqual(graph.path("start", "start"), ["start"])
        self.assertIsNone(graph.path("goal", "start"))
        self.assertIsNone(graph.path("absent", "goal"))

    def test_graph_path_handles_deep_and_broad_graphs(self):
        graph = KnowledgeGraph()
        for index in range(5000):
            graph.add_edge(str(index), str(index + 1))
        self.assertEqual(graph.path("0", "5000"), list(map(str, range(5001))))
        broad = KnowledgeGraph()
        for index in range(5000):
            broad.add_edge("root", str(index))
        self.assertEqual(broad.path("root", "4999"), ["root", "4999"])

    def test_provenance_ledger_hash_chain_verifies(self):
        ledger = ProvenanceLedger()
        ledger.add("route", {"engine": "reasoning.deductive"})
        ledger.add("result", {"valid": True})
        self.assertTrue(ledger.verify())


class AdaptiveRouterTests(unittest.TestCase):
    def test_capability_matrix_projects_all_21_agents(self):
        matrix = build_capability_matrix()
        self.assertEqual(len(matrix.agents), 21)
        self.assertTrue(matrix.capable("logical_validity"))

    def test_router_produces_traceable_result(self):
        router = AdaptiveInferenceRouter()
        result = router.route(
            objective="Deduce the conclusion using modus ponens",
            agent_id="a01",
            agent_permissions={"reason.advisory"},
        )
        self.assertEqual(result.task_class, "deduction")
        self.assertEqual(result.required_capabilities, ("logical_validity", "rule_application"))
        self.assertTrue(result.channels_selected)
        self.assertFalse(result.executed_external_action)
        self.assertIn("grounding evidence for objective", result.evidence_requests)
        # Planning without premises is not a solved inference.
        self.assertTrue(result.escalation["required"])

    def test_router_escalates_on_high_complexity(self):
        router = AdaptiveInferenceRouter()
        result = router.route(
            objective="Forecast the probability of failure",
            agent_id="a13",
            agent_permissions={"reason.advisory"},
            complexity="high",
        )
        self.assertTrue(result.escalation["required"])
        self.assertIn("task_complexity=high", result.escalation["reasons"])
        self.assertIn("independent verification evidence", result.evidence_requests)

    def test_router_detects_contradiction_and_requests_evidence(self):
        router = AdaptiveInferenceRouter()
        result = router.route(
            objective="Diagnose the black screen",
            agent_id="a19",
            agent_permissions={"reason.advisory"},
            hypotheses=[{"id": "h1", "proposition": "cable", "prior": 0.7, "explains": [1]}],
            evidence=[{"proposition": "power on"}, {"proposition": "screen black"}],
            complexity="medium",
        )
        self.assertTrue(result.contradictions)
        self.assertTrue(result.escalation["required"])
        self.assertIn("discriminating evidence for contradictory results", result.evidence_requests)

    def test_router_recovers_after_malformed_input_and_keeps_serving(self):
        router = AdaptiveInferenceRouter()
        for malformed in ({}, {"objective": 123}, {"agent_id": "a01"}):
            with self.assertRaises((ValueError, TypeError, KeyError, AttributeError)):
                router.route(**malformed)
        result = router.route(
            objective="Deduce the conclusion using modus ponens",
            agent_id="a01",
            agent_permissions={"reason.advisory"},
        )
        self.assertEqual(result.task_class, "deduction")
        self.assertFalse(result.executed_external_action)


class RouterResultScopeTests(unittest.TestCase):
    def test_zero_confidence_is_not_a_contradiction(self):
        result = ChannelResult("channel.direct", True, {"planning_only": True}, 0.0)
        self.assertEqual(AdaptiveInferenceRouter._detect_contradictions([result]), [])

    def test_review_does_not_outscore_answer(self):
        answer = ChannelResult("channel.direct", True, {"proposition": "candidate"}, 0.6)
        review = ChannelResult("channel.independent-critique", True, {"objections": []}, 0.99)
        self.assertEqual(AdaptiveInferenceRouter._best_result([answer, review]), answer.result)
        self.assertEqual(AdaptiveInferenceRouter._best_confidence([answer, review]), 0.6)

    def test_planning_only_has_no_answer(self):
        plan = ChannelResult("channel.direct", True, {"planning_only": True}, 0.9)
        self.assertEqual(AdaptiveInferenceRouter._best_result([plan]), {})
        self.assertEqual(AdaptiveInferenceRouter._best_confidence([plan]), 0.0)

    def test_synthetic_critique_is_not_independent_verification(self):
        result = run_channel("channel.independent-critique", {"candidate": {"proposition": "p", "confidence": 0.5}})
        self.assertTrue(result.result["diagnostic_only"])
        self.assertFalse(result.result["independent_review_verified"])
        self.assertEqual(result.confidence, 0.0)

    def test_unverified_route_escalates(self):
        result = AdaptiveInferenceRouter().route(objective="Deduce the conclusion", agent_id="a01")
        self.assertFalse(result.conclusion["verified"])
        self.assertIn("verification_not_established", result.escalation["reasons"])
        self.assertTrue(result.escalation["required"])


class AcademyExerciseTests(unittest.TestCase):
    def test_twelve_section77_exercises_are_defined(self):
        self.assertEqual(len(SECTION77_EXERCISES), 12)

    def test_all_exercises_run_traceably_without_side_effects(self):
        outcomes = run_section77_exercises()
        qualification = academy_qualification(outcomes)
        self.assertEqual(qualification["status"], "PASS")
        self.assertTrue(all(row["trace_id"] for row in outcomes if row["status"] == "COMPLETED"))
        self.assertTrue(all(not row["executed_external_action"] for row in outcomes))

    def test_high_complexity_exercises_escalate(self):
        outcomes = run_section77_exercises()
        escalated = {
            row["exercise_id"]
            for row in outcomes
            if row["exercise_id"].startswith(("academy.multi-model-disagreement",
                                              "academy.tool-failure",
                                              "academy.provider-outage"))
            and row["escalation"]
        }
        self.assertEqual(
            escalated,
            {
                "academy.multi-model-disagreement",
                "academy.tool-failure",
                "academy.provider-outage",
            },
        )


if __name__ == "__main__":
    unittest.main()
