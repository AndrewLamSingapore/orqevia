"""Deterministic product/security checks in isolated data directories only."""
import os,sys,uuid
from pathlib import Path
from validate_canonical import ROOT,validate

def main():
    validate()
    data=Path(os.environ['ORQEVIA_DATA_DIR']).resolve()
    data.mkdir(parents=True,exist_ok=True)
    os.environ.setdefault('ORQEVIA_COMPUTE_QUEUE_DB',str(data/'queue.db'))
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(ROOT))
    import pytest
    class Fixtures:
        @pytest.fixture
        def tmp_path(self):
            path=data/('test-'+uuid.uuid4().hex);path.mkdir();return path
    names=['canonical_state','registry_v1','agent_registry','task_continuation','interface_contract','pwa_sessions','interface_telemetry','interface_telemetry_counts',
           'product_handoff','operational_workflows','workflow_objective_integration',
           'cloud_capacity_recovery','huggingface_provider','hf_file_secret','production_compatibility','public_task_errors',
           'interface_server','consequential_intent','stable_spine','sink_guard',
           'provider_failure_boundaries','interface_cloud_policy',
           'direct_execution','connector_sdk']
    names.extend(['agent_coaching','coaching_observation','autonomy_sync_receipts','reconciliation_register_archive'])
    names.extend(['academy', 'academy_api', 'probability_curriculum'])
    names.extend(['activity_pockets', 'pif_acceleration', 'docker_storage'])
    names.extend(['docker_model_init', 'retired_http_bootstrap'])
    names.extend(['pif', 'pif_validation_performance', 'mel', 'intelligence_capabilities_api'])
    names.append('workspace_observation')
    names.append('supreme_intelligence_benchmark')
    names.append('supreme_independence_candidate')
    names.append('independence_dependency_matrix')
    names.append('capability_router')
    names.append('model_capability_verifier')
    names.append('model_store_preflight')
    names.extend(['runtime_binding', 'measured_compute_profile'])
    names.append('governed_knowledge')
    names.append('governed_knowledge_durability')
    names.append('hybrid_memory_coherence')
    names.append('context_pack')
    names.append('deterministic_ops')
    names.append('next_integration')
    names.append('cognitive_exact_execution')
    names.append('memory_durability_verifier')
    names.extend(['canonical_secret_scan', 'canonical_json_files', 'status_authority'])
    names.append('structured_output')
    names.append('contribution_ledger')
    names.append('structured_output_verifier')
    names.append('semantic_evidence_adversarial')
    names.extend(['exposure_intelligence', 'exposure_api'])
    names.append('authoritative_result_metadata')
    names.append('supreme_integration')
    names.append('supreme_integration_verifier')
    names.append('candidate_manifest')
    names.append('independence_phase_verifier')
    names.append('vision_evidence')
    names.append('vision_adversarial')
    names.append('vision_candidate_verifier')
    names.append('orqevia_response_contract')
    names.append('orqevia_candidate_verifier')
    names.append('application_boundaries')
    names.append('repository_workflow_identity')
    names.append('external_work_receipts')
    names.append('capability_register')
    names.append('cross_domain_security_closure')
    names.append('engineering_verification_gate')
    names.append('candidate_provenance')
    names.append('aef_controls_verifier')
    names.append('metacognition')
    names.append('metacognitive_evaluation')
    names.append('general_intelligence')
    names.append('general_intelligence_evaluation')
    names.append('general_intelligence_verifier')
    names.append('competence_frontier')
    names.append('competence_frontier_evaluation')
    names.append('portfolio_reconciliation')
    names.extend(['portfolio_connection_lifecycle', 'sql_python_fabric_qualification', 'portfolio_graph_integrity'])
    names.extend(['compute_ledger', 'portfolio_replay_admission', 'sync_portable_mirror'])
    names.append('evidence_lens_qualification_receipt')
    names.append('lens_claim_authority_current')
    names.append('evidence_lens_live_slice')
    names.append('job_queue')
    names.append('hf_qa_server')
    names.append('agent_role_contract_matrix')
    names.append('agent_identity_offline_proof')
    names.append('agent_certification')
    names.append('agent_certification_manifest_json')
    names.append('agent_capability_route')
    names.append('agent_cert_attestation')
    names.append('agent_cert_ed25519')
    names.append('agent_cert_signer')
    names.append('agent_cert_azure_es256')
    names.append('agent_cert_azure_signer')
    names.append('azure_verifier_live_canary')
    names.append('azure_verifier_observation_canary')
    names.append('agent_cert_plan')
    names.append('agent_execution_probe')
    names.append('agent_execution_live')
    names.extend(['harness_api', 'agent_dispatch_api', 'objective_api', 'interface_node',
                  'live_lease_enforcement', 'skill_router', 'intelligence_api'])
    names.append('agent_cert_cases')
    names.append('agent_capability_observatory')
    names.append('agent_cert_numeric')
    names.append('agent_cert_json_boundaries')
    names.append('agent_cert_numeric_boundaries')
    names.append('agent_cert_rates')
    names.append('agent_cert_weighted')
    names.append('agent_cert_data_quality')
    names.append('agent_cert_portfolio')
    names.append('agent_cert_cost')
    names.append('agent_cert_a28_risk')
    names.append('agent_cert_a29_release')
    names.append('agent_cert_role_g1')
    names.append('agent_cert_role_group_two')
    names.append('multi_invocation')
    names.append('ssd_thermal')
    names.append('rollback_delta')
    names.append('agent_cert_boundary')
    names.append('agent_cert_a17_boundary')
    names.append('agent_cert_execution')
    names.extend(['agent_artifact_runtime_binding', 'agent_cert_deterministic_observation',
                  'agent_cert_transport', 'agent_cert_cloud_observation',
                  'agent_cert_review_tool', 'agent_cert_review_dispatch',
                  'agent_cert_reviewed_signing', 'sign_admitted_agent_cases',
                  'collect_agent_cert_case', 'agent_cert_success_error_contract'])
    names.append('a19_reviewed_case_admission_20261007')
    names.extend(['agent_cert_identity_review', 'agent_cert_identity_dispatch',
                  'agent_cert_identity_signing'])
    names.extend(['agent_cert_initialization', 'agent_cert_initialization_review',
                  'agent_cert_initialization_dispatch', 'agent_cert_initialization_signing',
                  'agent_cert_initialization_fleet', 'agent_cert_initialization_fleet_events',
                  'agent_cert_secondary_roles', 'agent_cert_secondary_execution',
                  'agent_cert_secondary_integration', 'agent_cert_secondary_transport'])
    names.extend(['agent_cert_readiness', 'objective_domain_provenance'])
    names.append('collect_agent_cert_event')
    names.extend(['agent_cert_event_api', 'agent_cert_operator_io',
                  'agent_cert_a19_general', 'agent_cert_a19_general_integration'])
    names.extend(['agent_cert_a19_baseline', 'agent_cert_a19_baseline_integration',
                  'agent_cert_artifact_events'])
    names.extend(['agent_cert_artifact_paths', 'agent_cert_artifact_signing',
                  'agent_cert_artifact_admission', 'agent_cert_operator_artifact'])
    names.extend(['agent_cert_authority_events', 'agent_cert_authority_chain'])
    names.append('agent_cert_hf_case_provider')
    names.append('backend_fault_diagnostics')
    names.append('mlp_fabric')
    names.append('hf_admission')
    names.append('hf_prompt_scope')
    names.append('agent_cert_a19_cases')
    names.extend(['agent_cert_a19_format_contract', 'agent_cert_role_review',
                  'agent_cert_review_tool_cases', 'agent_cert_transport_cases',
                  'agent_cert_case_bridge', 'agent_cert_case_bridge_independent',
                  'agent_cert_dispatch_cases'])
    names.append('provider_rejection_ambiguity')
    names.append('provider_attribution')
    names.extend(['hf_fallback','provider_circuit','provider_circuit_integration','hf_serverless','objective_inference_evidence'])
    names.append('hf_observation_api')
    names.append('hf_qa_execution')
    names.append('system_architecture')
    names.extend(['authorized_assessment_regressions', 'quality_role_routing_regressions'])
    names.extend(['response_schema', 'role_structured_execution',
                  'agent_cert_structured_roles','agent_cert_structured_input_roles'])
    names.extend(['local_knowledge_boundary','workspace_capabilities','local_diagnostic_installation'])
    names.extend(['pwa_open_access', 'lan_tls_repair', 'intelligence_read_capacity'])
    names.append('sovereign_plane')
    names.append('staging_model_proxy')
    names.extend(['observation_integrations', 'semantic_entailment'])
    names.extend(['collective_intelligence', 'collective_runtime', 'collective_repair', 'collective_api'])
    names.append('fabric_adapters')
    names.extend(['fabric_registry', 'fabric_verification', 'repository_evaluation'])
    names.extend(['fabric_runtime', 'fabric_analytics', 'fabric_foundations', 'fabric_multimodal', 'fabric_speech'])
    names.extend(['fabric_adapter_runtime_coverage', 'fabric_operation_admission', 'fabric_queue_metrics'])
    names.append('fabric_browser')
    names.append('fabric_research')
    names.extend(['resource_guardian', 'home_eco', 'background_admission',
                  'eco_runtime_benchmark', 'runtime_compliance_observer', 'single_flight'])
    names.extend(['deterministic_scheduling', 'operational_health_collector'])
    names.extend(['capability_depot', 'evidence_lens_bridge', 'evolution_experiments',
                  'native_runtime_configuration', 'qualification_reservation',
                  'service_health_probes', 'historical_source_preparation',
                  'control_surface_contract', 'pwa_bridge_cookie_compatibility'])
    names.extend(['capability_selection', 'sqlite_backup', 'project_workflows', 'offline_survival'])
    names.extend(['duplicate_primitives', 'local_storage_simplification'])
    names.append('public_execution_lab')
    names.append('local_inference_policy')
    names.append('gateway_config_preflight')
    # Mandatory offline inference, certification and collaboration regressions.
    names.extend([
        'hyper_inference',
        'inference_correctness_audit',
        'inference_engine_correctness',
        'adaptive_routing_audit',
        'inference_evidence_calibration',
        'numerical_inference_audit',
        'inference_channel_assurance',
        'semantic_routing_shadow',
        'semantic_routing_benchmark',
        'shared_inference_primitives',
        'inference_proxy_integrity',
        'inference_evaluator_integrity',
        'multi_specialist_evidence',
        'collective_certification_coverage',
        'collective_contract_diagnostics',
        'competence_evidence_integrity',
        'collaborative_handoff_integrity',
        'workflow_engine',
        'workflow_handoff',
        'handoff',
    ])
    names.extend([
        'symbolic_search_maturity',
        'hybrid_constraint_maturity',
        'hybrid_benchmark_admission',
        'hyper_inference_retrieval_boundary',
        'hyper_inference_candidate_order',
        'hyper_inference_constraint_contract',
    ])
    names.extend(['academy_heldout_integrity', 'library_acceptance_integrity', 'retrieval_qualification'])
    names.extend(['civilian_observation_fixture', 'civilian_predictive_benchmark',
                  'civilian_predictive_decision', 'civilian_institutional_learning', 'civilian_metacognitive_audit', 'civilian_empirical_co2'])
    names.extend(['source_audit_boundaries', 'failsafe'])
    names.extend(['agent_notebooks', 'notebook_registry_migration', 'notebook_certification_transport', 'qualify_semantic_holdout'])
    # Existing offline privacy, numeric and routing regressions are mandatory.
    names.extend([
        'bayesian_probability_integrity', 'bayesian_holdout', 'reasoning_budgets',
        'provider_runtime', 'openai_deepseek_gateway', 'forecast_workflow',
        'privacy_masking', 'security_regressions', 'routing_policy', 'target_routing',
        'higgsfield_file_secret', 'coaching_execution_budgets', 'phase2_application_isolation',
    ])
    if len(names) != len(set(names)):
        raise RuntimeError("duplicate canonical test suite registration")
    paths=[ROOT/'tests'/('test_'+name+'.py') for name in names]
    # Missing suites must fail visibly rather than silently reducing coverage.
    missing=[str(p.relative_to(ROOT)) for p in paths if not p.is_file()]
    if missing:raise RuntimeError({'missing_test_suites':missing})
    return pytest.main(['-p','no:cacheprovider','-p','no:tmpdir','-q','-rs',
                       '--junitxml',str(data/'canonical-ci.xml'),*[str(p) for p in paths]],plugins=[Fixtures()])
if __name__=='__main__':raise SystemExit(main())
