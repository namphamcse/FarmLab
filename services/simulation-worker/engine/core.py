"""TODO shared: SimulationState, from_config, with_updates and model composition.

Planned sequence: weather -> soil -> nutrients -> updated state.
Only the owning Worker can mutate a run. All deltas use simulated seconds.
State/config types must be agreed before implementing individual models.
"""
