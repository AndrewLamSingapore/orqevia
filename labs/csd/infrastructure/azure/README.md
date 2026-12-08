# ORQEVIA CSD Azure network laboratory

Status: template authored and JSON/scope checked; ARM provider validation, what-if and actual deployment not executed. This is an isolated coursework exercise for AZ-104 Lab 1 (ARM), Lab 4 (virtual networking) and a portion of the secure networking Applied Skills objective. It is not a production gateway deployment or proof of network enforcement.

## Design

The ARM template contains one virtual network, one subnet and one NSG. The NSG explicitly denies all inbound and outbound traffic. Default outbound access is disabled. No VM, public IP, NAT gateway, database, role assignment, peering, credentials or hosted API is created. The subnet is intentionally unusable for application traffic until a later isolated exercise explicitly designs narrow permitted flows.

## Validate safely

Use a disposable, explicitly authorized coursework subscription/resource group. Never point these commands at an existing production resource group. Verify subscription and resource group identity, permissions and cost boundary first. Set LAB_RG only to a new, empty lab resource group created under the school's approved procedure. Use the reviewed file from this checkout.

    az account show --query "{name:name,id:id,tenantId:tenantId}" -o json
    az group show --name "$LAB_RG" --query "{name:name,id:id,location:location}" -o json
    az resource list --resource-group "$LAB_RG" --query "[].{name:name,type:type}" -o table
    az deployment group validate --resource-group "$LAB_RG" --template-file labs/csd/infrastructure/azure/network.json
    az deployment group what-if --resource-group "$LAB_RG" --template-file labs/csd/infrastructure/azure/network.json --mode Incremental

Inspect the what-if output for only the expected NSG, VNet and subnet configuration. Stop on unexpected changes, authorization errors, unsupported API versions, or existing resources. The what-if output can be incomplete; it is not proof of enforcement.

No apply is authorized by this source batch. A later instructor-approved lab exercise may deploy in the dedicated resource group, inspect effective network policies using disposable test resources, and remove only the resources created for the exercise. Do not add public ingress or route traffic to ABEX/DELL. Record costs and cleanup evidence. Azure identity, policy, storage, monitoring, compute, recovery and the remaining AZ-104 labs still require their own exercises.

## Evidence

Record commit, Azure CLI version, masked subscription identity, template validation, reviewed what-if, actual deployment receipt only if executed, and any limitations. Do not record secrets, real customer records or credentials. Independently explain ARM declarations, dependencies, address ranges, NSG rules and the distinction between declarative configuration and verified runtime behavior.

SilverCare SG is excluded entirely.
