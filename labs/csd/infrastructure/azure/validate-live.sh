#!/usr/bin/env bash
# Non-provisioning validation only, using an existing authorized lab session.
set -euo pipefail
umask 077
if [ "$#" -ne 4 ]; then
  echo 'Usage: bash validate-live.sh APPROVED_SUBSCRIPTION_UUID APPROVED_TENANT_UUID EMPTY_LAB_RESOURCE_GROUP PRIVATE_EVIDENCE_DIRECTORY' >&2
  exit 2
fi
subscription="$1"
tenant="$2"
group="$3"
evidence="$4"
uuid='^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
[[ "$subscription" =~ $uuid && "$tenant" =~ $uuid ]]
[[ "$group" =~ ^orqevia-csd-lab-[a-zA-Z0-9-]{1,40}$ ]]
command -v az >/dev/null
command -v python3 >/dev/null
repo="$(git rev-parse --show-toplevel)"
cd "$repo"
test -z "$(git status --porcelain --untracked-files=no)"
sha="$(git rev-parse HEAD)"
template="$repo/labs/csd/infrastructure/azure/network.json"
expected=e914c717f78b1803e1331aeee2cbae75baec435429f04acf1c3b60bcdb07d5a9
actual="$(sha256sum "$template" | cut -d' ' -f1)"
test "$actual" = "$expected"
# Never create evidence inside the repository or reuse an existing directory.
evidence="$(realpath -m "$evidence")"
case "$evidence/" in "$repo/"*) echo 'Evidence must stay outside Git.' >&2; exit 2;; esac
test ! -e "$evidence" && test ! -L "$evidence"
mkdir -m 0700 -- "$evidence"
status=FAILED
trap 'printf "%s\n" "$status" > "$evidence/terminal-status.txt"' EXIT
az version -o json > "$evidence/cli-version.json"
az account show --subscription "$subscription" -o json > "$evidence/account.private.json"
az group show --subscription "$subscription" --name "$group" -o json > "$evidence/group.private.json"
python3 -I - "$subscription" "$tenant" "$group" "$evidence" <<'PY'
import json
import sys
from pathlib import Path
subscription, tenant, group, directory = sys.argv[1:]
root = Path(directory)
account = json.loads((root / "account.private.json").read_text())
resource_group = json.loads((root / "group.private.json").read_text())
assert account["id"].lower() == subscription.lower()
assert account["tenantId"].lower() == tenant.lower()
assert account["state"] == "Enabled"
assert resource_group["id"].lower() == f"/subscriptions/{subscription}/resourceGroups/{group}".lower()
assert resource_group["name"].lower() == group.lower()
assert resource_group["properties"]["provisioningState"] == "Succeeded"
assert resource_group.get("tags", {}).get("Project") == "ORQEVIA"
assert resource_group.get("tags", {}).get("Environment") == "csd-lab"
print("Explicit subscription, tenant, resource group and lab tags verified.")
PY
az resource list --subscription "$subscription" --resource-group "$group" -o json > "$evidence/resources-before.private.json"
python3 -I - "$evidence/resources-before.private.json" <<'PY'
import json, sys
from pathlib import Path
assert json.loads(Path(sys.argv[1]).read_text()) == [], "Lab group must be empty"
PY
deployment="oq-validate-$(date -u +%Y%m%d%H%M%S)"
# These are validation and what-if operations only. No create/delete/apply,
# provider registration, resource group mutation or subscription switch.
az deployment group validate --subscription "$subscription" --resource-group "$group" \
  --name "$deployment" --template-file "$template" --mode Incremental \
  --only-show-errors -o json > "$evidence/validation.private.json"
az deployment group what-if --subscription "$subscription" --resource-group "$group" \
  --name "$deployment" --template-file "$template" --mode Incremental \
  --no-pretty-print --only-show-errors -o json > "$evidence/what-if.private.json"
az resource list --subscription "$subscription" --resource-group "$group" -o json > "$evidence/resources-after.private.json"
python3 -I - "$evidence" "$sha" "$actual" "$subscription" "$group" <<'PY'
import json
import sys
from pathlib import Path
directory, revision, digest, subscription, group = sys.argv[1:]
root = Path(directory)
validation = json.loads((root / "validation.private.json").read_text())
assert isinstance(validation, dict) and not validation.get("error"), "Validation returned an error"
assert validation.get("properties", {}).get("provisioningState") == "Succeeded", "No explicit validation success"
plan = json.loads((root / "what-if.private.json").read_text())
assert isinstance(plan, dict) and not plan.get("error"), "What-if returned an error"
assert plan.get("status") == "Succeeded", "No explicit what-if success"
changes = plan.get("changes")
assert isinstance(changes, list) and changes, "No inspectable change set"
prefix = f"/subscriptions/{subscription}/resourceGroups/{group}/providers/Microsoft.Network/".lower()
nsg = prefix + "networksecuritygroups/orqevia-csd-lab-nsg"
vnet = prefix + "virtualnetworks/orqevia-csd-lab-vnet"
allowed = {nsg, vnet, vnet + "/subnets/private-lab"}
seen = set()
for change in changes:
    rid = change["resourceId"].lower()
    assert rid in allowed and rid not in seen, "Unreviewed or duplicate planned resource"
    assert change["changeType"] == "Create", "Only expected resource creation may be proposed"
    seen.add(rid)
assert {nsg, vnet}.issubset(seen), "Missing expected proposed resources"
assert json.loads((root / "resources-after.private.json").read_text()) == [], "Resource group no longer empty"
receipt = {
    "status": "PASS",
    "revision": revision,
    "template_sha256": digest,
    "provider_validation": True,
    "what_if": True,
    "scope_check": "expected create-only resource IDs",
    "planned_resource_count": len(seen),
    "resource_group_empty_after": True,
    "deployment_executed": False,
    "requires_manual_property_review": True,
    "network_enforcement_verified": False,
}
(root / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
print(json.dumps(receipt, indent=2))
PY
status=VALIDATION_AND_SCOPE_CHECK_PASSED
echo 'Inspect private what-if properties before any separate deployment decision. No deployment executed.'
