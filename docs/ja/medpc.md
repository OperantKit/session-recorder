# MED-PC のデータを変換する

:gb: [English](../en/medpc.md)

MED-PC のデータファイルには、出来事のコードが何を意味するかが書かれていません。それを決めているのは、ファイルを書いた MSN プログラムです。そのため `medpc_to_okl` は、`session_recorder.medpc.PROTOCOLS` のうちの 1 つをプロトコルとして受け取ります。組み込みの 4 つのプロトコル (`bernardy-vdrl`、`bernardy-training`、`sosa-inh`、`mccutcheon-prpr`) は、3 つの公開データセット (Bernardy, 2025; McCutcheon, 2022; Sosa et al., 2026) の公開されたプログラムに対応しています。Annotated 形式のファイルは `MSN:` の行からプロトコルを判定します。FORMAT 4 のファイルにはプログラム名が無いため、`protocol=` の指定が必要です。

```python
from pathlib import Path

from session_recorder import read_log
from session_recorder.medpc import medpc_to_okl, read_medpc

Path("JL4.txt").write_text(  # MED-PC FORMAT 1 (Annotated) のファイル
    "Start Date: 08/19/24\nEnd Date: 08/19/24\nSubject: JL4\nExperiment: VDRL\n"
    "Group: 1\nBox: 4\nStart Time:  9:51:02\nEnd Time: 11:08:00\nMSN: Training\n"
    "A:\n     0:  0.000  270000.000  60.000  3.000  30.000\n"
    "C:\n     0:  0.111  2742.200  5763.400  27000.999\n"
)
for i, session in enumerate(read_medpc("JL4.txt")):
    result = medpc_to_okl(session, f"session_{i}.txt")  # プロトコルは MSN から判定
    assert result.primary + sum(result.unmapped.values()) == result.source_events

log = read_log("session_0.txt")
print(log.meta.metadata["schedule.spec_dsl"], [type(e).__name__ for e in log.events])
# VI 30s ['StateChangeEvent', 'ResponseEvent', 'ReinforcerStartEvent', 'StateChangeEvent']
```

元のファイルの出来事はすべて、1 行に書かれるか、対応なし (ヘッダの `medpc.unmapped_codes`) として数えられます。ファイルに記録されていないセッション開始など、変換の側で足した行は `medpc.synthesised_lines` に数えられます。別の MSN プログラムを読むには、`MedPcSession` を `Converted` に変える関数を書き、`Protocol` として登録してください。

MED-PC の取り込みが読めるのは、プロトコルのあるプログラムだけです。それらのプログラムが記録する餌皿への頭部の進入・退出は拡張の種類 `head_entry` / `head_exit` として書かれ、`read_log` はこれらを `events` ではなく `raw_records` に入れます。

## 参考文献

- Bernardy, J. L. (2025). *Supplemental material: Feedback function and performance on variable differential reinforcement of low rates: Tempus urgit vel abundat?* [Data set]. Harvard Dataverse. https://doi.org/10.7910/DVN/BXVB2F
- McCutcheon, J. (2022). *Progressive ratio in protein-restricted vs. non-restricted rats* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.5409201
- Sosa, R., Mata-Luévanos, J., Tapia-de-Jesús, A., Saavedra, P., & Buenrostro-Jáuregui, M. (2026). *Longitudinal association between different indices of behavioral inhibition* [Data set]. Zenodo. https://doi.org/10.5281/zenodo.19164959
