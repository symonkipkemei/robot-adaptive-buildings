"""What step 01 does to the IFC. To add a job, write a strategy in Impl/ and list it here; they run in this order.

    HEALINGS       change the IFC:  heal(source, target) -> a line or two on what changed
    VALIDATIONS    check the IFC:   validate(path) -> [(level, requirement, message)]
"""

from strategies.Impl.healing import recover_lift_shafts, recover_openings, recover_spaces, tessellate_surfaces
from strategies.Impl.validation import export_requirements

HEALINGS = {
    "tessellate-surfaces": tessellate_surfaces.heal,
    "recover-openings": recover_openings.heal,  # before spaces: a gap a recovered door reaches gets a room
    "recover-spaces": recover_spaces.heal,  # after tessellation, so it reads what the pipeline will read
    "recover-lift-shafts": recover_lift_shafts.heal,
}
VALIDATIONS = {"export-requirements": export_requirements.validate}
