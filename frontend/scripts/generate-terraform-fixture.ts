// Prints the representative Terraform export to stdout. Bundled with
// rolldown (already a frontend dependency) by
// scripts/terraform_validate.sh — no extra tooling, no network.
import { designToTerraform } from '../src/terraformExport';
import { TERRAFORM_FIXTURE, TERRAFORM_FIXTURE_NAME } from '../src/terraformFixture';

process.stdout.write(designToTerraform(TERRAFORM_FIXTURE_NAME, TERRAFORM_FIXTURE));
