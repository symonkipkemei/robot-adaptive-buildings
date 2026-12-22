"""How rooms get assigned to flats. Strategies run in this order, each on the rooms the last ones left.

    assign(evidence, common, unassigned) -> [{"rooms", "front_doors", "method"}]

To add one, such as an agent reading the plans for the rooms left over, write it in Impl/ and list it here.
"""

from strategies.Impl import room_connectivity

ZONE_STRATEGIES = [room_connectivity.assign]
