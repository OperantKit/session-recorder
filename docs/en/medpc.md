# Converting MED-PC data

:jp: [日本語版](../ja/medpc.md)

A MED-PC data file does not say what its event codes mean; the MSN program that wrote it does. `medpc_to_okl` therefore takes a protocol, one of `session_recorder.medpc.PROTOCOLS`. The four built-in protocols (`bernardy-vdrl`, `bernardy-training`, `sosa-inh`, `mccutcheon-prpr`) cover the published programs of three public datasets (Bernardy, 2025; McCutcheon, 2022; Sosa et al., 2026). Annotated files are matched to a protocol by their `MSN:` line; FORMAT 4 files carry no program name and need `protocol=`.

```python
from pathlib import Path

from session_recorder import read_log
from session_recorder.medpc import medpc_to_okl, read_medpc

Path("JL4.txt").write_text(  # a MED-PC FORMAT 1 (Annotated) file
    "Start Date: 08/19/24\nEnd Date: 08/19/24\nSubject: JL4\nExperiment: VDRL\n"
    "Group: 1\nBox: 4\nStart Time:  9:51:02\nEnd Time: 11:08:00\nMSN: Training\n"
    "A:\n     0:  0.000  270000.000  60.000  3.000  30.000\n"
    "C:\n     0:  0.111  2742.200  5763.400  27000.999\n"
)
for i, session in enumerate(read_medpc("JL4.txt")):
    result = medpc_to_okl(session, f"session_{i}.txt")  # protocol guessed from MSN
    assert result.primary + sum(result.unmapped.values()) == result.source_events

log = read_log("session_0.txt")
print(log.meta.metadata["schedule.spec_dsl"], [type(e).__name__ for e in log.events])
# VI 30s ['StateChangeEvent', 'ResponseEvent', 'ReinforcerStartEvent', 'StateChangeEvent']
```

Every source event becomes one line or is counted as unmapped (`medpc.unmapped_codes` in the header); lines the converter adds, such as a session start the file does not record, are counted in `medpc.synthesised_lines`. To read another MSN program, write a function that turns a `MedPcSession` into a `Converted` and register it as a `Protocol`.

The MED-PC importer reads only programs with a protocol. Food-cup entries and exits from those programs are written as the extension types `head_entry` / `head_exit`; `read_log` keeps them in `raw_records`, not in `events`.

## References

- Bernardy, J. L. (2025). *Supplemental material: Feedback function and performance on variable differential reinforcement of low rates: Tempus urgit vel abundat?* [Data set]. Harvard Dataverse. https://doi.org/10.7910/DVN/BXVB2F
- McCutcheon, J. (2022). *Progressive ratio in protein-restricted vs. non-restricted rats* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.5409201
- Sosa, R., Mata-Luévanos, J., Tapia-de-Jesús, A., Saavedra, P., & Buenrostro-Jáuregui, M. (2026). *Longitudinal association between different indices of behavioral inhibition* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.19164959
