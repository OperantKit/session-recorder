# session-recorder

:gb: [English README](README.md)

**セッション記録の Python 実装。**

セッションの出来事を [OperantKitLog](https://github.com/OperantKit/OperantKitLog) (OKL) のテキストへ写し、テキストを型のある出来事へ戻す。出来事の型と、受け手の契約 `EventSink` を定める。実行と分析は、この記録を境に分かれる。

## 保証

- **逐次性。** `OklSink.emit` は、行をファイルに書き終えてから返る。プログラムが途中で止まっても、それまでの行は残る。
- **非上書き。** 中身のあるファイルには、ヘッダを書かず例外とする。既存の記録を壊さない。
- **宣言の先行。** ヘッダより前の出来事と、ヘッダに宣言のない種類は書けない。
- **不完全な行の除去。** 書き込みの途中で切れた最後の行を捨て、それ以前を読む。
- **仕様への適合。** OperantKitLog の[適合テスト](https://github.com/OperantKit/OperantKitLog/tree/main/spec/conformance)で検査する。

## インタフェース

```python
from session_recorder import OklSink, ReinforcerEndEvent, ReinforcerStartEvent, ResponseEvent, read_log

sink = OklSink("fr3.txt")
sink.write_header(session_name="demo", clock_type="VirtualClock", session_start=0.0,
                  metadata={"dsl": "FR 3"})
for i, t in enumerate([1.0, 2.0, 3.0], start=1):
    sink.emit(ResponseEvent(id=i, timestamp=t))
sink.emit(ReinforcerStartEvent(id=1, timestamp=3.0))
sink.emit(ReinforcerEndEvent(id=1, timestamp=6.0))  # 3 秒間の提示

log = read_log("fr3.txt")
print(log.meta.metadata["dsl"], len(log.events))  # FR 3 5
```

`fr3.txt` の本体は次のとおりである。左から、時刻 (秒)、出来事の種類、その列を示す。

```text
1.0	response	1	-	-
2.0	response	2	-	-
3.0	response	3	-	-
3.0	reinforcer_start	1	1.0	-
6.0	reinforcer_end	1	-
```

| 対象 | 用いるもの |
|---|---|
| フェーズの区切り | `write_phase_enter`、`write_phase_exit` |
| 刺激の提示 | `write_stimulus_on`、`write_stimulus_off` |
| ディスクの遅延からの分離 | `BackgroundOklSink` |
| 大きな記録の逐次読み取り | `iter_records` |
| セッションと馴化の分離 | `schedule_sections`、`phase_sections` |

`BackgroundOklSink` は、書き込みを待たずに返る。その代わり、強制終了されたときに未書き込みの行を失う。[書き手と読み手の詳細](docs/ja/api.md) · [形式](docs/ja/format.md)

## MED-PC の変換

MED-PC IV・V のデータファイルを OKL に変換する。変換元の出来事は、行として書かれるか、対応のないコードとして数えられる。黙って失われるものはない。

MED-PC のファイルには、コードの意味が書かれていない。変換には、そのファイルを書いたプログラムに対応する記述を要する。組み込みの記述のほか、利用者も定義できる。[変換の手順](docs/ja/medpc.md)

## 導入

Python 3.11 以上を要する。ほかのパッケージには依存しない。

```bash
pip install operantkit-session-recorder
```

import 名は `session_recorder` である。

## 境界

- セッションを進めない。出来事は、実行する側が与える。
- 1 つのファイルは、1 つのセッションを収める。
- 書き終えた行を OS に渡すが、ディスクへの同期までは求めない。電源の喪失に対する保存は保証しない。

## 位置

| 層 | パッケージ |
|---|---|
| 記録の仕様 | [OperantKitLog](https://github.com/OperantKit/OperantKitLog) |
| セッションの進行 | [session-runner](https://github.com/OperantKit/session-runner) (`sink` に `OklSink` を渡す) |
| **記録の読み書き** | **session-recorder**、[session-recorder-rs](https://github.com/OperantKit/session-recorder-rs) |
| 図と分析 | [session-analyzer](https://github.com/OperantKit/session-analyzer) |

## 検証

```bash
pip install -e ".[test]"
pytest
```

## 文書

- [AI のコーディングエージェント向けの案内](AGENTS.md)

MIT ライセンス。[LICENSE](LICENSE)
