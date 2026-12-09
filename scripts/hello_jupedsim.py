"""JuPedSim hello-world: 50 people evacuate a 10x10 m room through a 1 m exit."""
import jupedsim as jps
from shapely import Polygon

# Walkable area: room 10x10 m plus a short 1 m-wide corridor stub on the right wall.
room = Polygon([(0, 0), (10, 0), (10, 4.5), (12, 4.5), (12, 5.5), (10, 5.5), (10, 10), (0, 10)])
exit_area = Polygon([(11.5, 4.5), (12, 4.5), (12, 5.5), (11.5, 5.5)])

sim = jps.Simulation(model=jps.CollisionFreeSpeedModel(), geometry=room, dt=0.01)
exit_id = sim.add_exit_stage(exit_area)
journey_id = sim.add_journey(jps.JourneyDescription([exit_id]))

# 50 agents placed in the left part of the room with >=0.5 m spacing.
spawn = Polygon([(0.5, 0.5), (7, 0.5), (7, 9.5), (0.5, 9.5)])
positions = jps.distribute_by_number(polygon=spawn, number_of_agents=50,
                                     distance_to_agents=0.5, distance_to_polygon=0.3, seed=1)
for pos in positions:
    sim.add_agent(jps.CollisionFreeSpeedModelAgentParameters(
        journey_id=journey_id, stage_id=exit_id, position=pos, desired_speed=1.34, radius=0.2))

while sim.agent_count() > 0 and sim.elapsed_time() < 300:
    sim.iterate()

print(f"JuPedSim OK: 50 agents evacuated in {sim.elapsed_time():.1f} s "
      f"(left inside: {sim.agent_count()})")
assert sim.agent_count() == 0
