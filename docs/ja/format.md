# OKL v1 — OperantKitLog v1

本ドキュメントは `session-recorder` が読み書きする wire format の
**正典仕様** である。**言語非依存**: 任意の実装 (Python / Rust /
TypeScript / ...) はこのスキーマにバイト単位で従うこと。

## なぜ新フォーマットか

旧 wire format (JSONL) は最初の実装からの引き継ぎで、他形式と比較されて
採用されたものではなかった。OKL v1 は 1 ファイルで以下 3 種の利用者を
同時に満たすために設計し直された:

- **ベンチ研究者** — 実験中に Notepad / `less` / `grep` で開く
- **パイプライン開発者** — Python / Rust の reader を書く
  (`session-analyzer`, `aba-advisor`, `session-visualizer` ほか)
- **HIL ベンチエンジニア** — ms 解像度の event を hot path で append。
  クラッシュ後の torn-write を検知できる必要がある

OKL v1 は JSONL に対して **人間可読性**・**素ツールでの開封しやすさ**
(Windows クリーンインストール環境でも `.txt` は Notepad で即開ける)・
**schema 進化と自己記述性**(codebook をファイル header に内蔵) で勝ち、
代償として 1 行あたりのわずかな冗長コストを払う (gzip でほぼ消える)。

## ファイル構造

セッションログは **UTF-8 テキストファイル**、拡張子 `.txt`。
ファイルは以下 3 部から構成される:

1. **マジックライン** — 先頭ちょうど `# OKL v1` の後ろに `\n`
2. **Header ブロック** — `#` で始まる 1 行以上の行、
   末尾は単独の `# ---` 行で終端する
3. **Body** — 1 record = 1 行の TAB 区切り

writer の改行は **LF (`\n`)**。reader は CRLF (`\r\n`) も受容し、
parse 前に行末の `\r` を strip しなければならない。**BOM は付けない**:
writer は出力してはならず、reader は先頭が `U+FEFF` で始まるファイルを
generic な「magic 不一致」ではなく明示的なエラーで拒否すること。

## Header

Header に含めるもの:

- `# session_name = "<文字列>"` — 必須。生成側ラベル
- `# clock_type = "<文字列>"` — 必須。clock 識別子
- `# session_start = <数値>` — 必須。session 開始時刻 (生成側時計の秒)
- 任意の top-level key (`session_recorder.SessionMeta` をミラー):
  - `# subject_id = "<str>"`
  - `# replication_index = <int>`
  - `# experiment_name = "<str>"`
  - `# protocol_id = "<str>"`
  - `# task_file_hash = "<str>"`
  - `# wall_clock_start = "<ISO 8601 datetime>"` — timezone-aware 推奨
- 任意の `# notes:` ブロック。続けて `#   "<note>"` を並べる。
  実験者の事後注釈
- 任意の `# meta:` ブロック。続けて `#   <key> = <value>` を並べる。
  自由形式の追加 metadata。key にはドットを許容 (namespace 用、例
  `subject.weight_g = 320`)。意味の決まった名前が 3 つある:
  `version.<package>`（使ったパッケージの版）、`seed`、`schedule_seed`。
  `session_recorder.provenance` が組み立て
  （パッケージとその依存の版は `installed_versions` が返す）、`read_provenance` が読む。
  ファイルに無い事は `None` か欠落のままで、推測で埋めない
- 必須の `# events:` ブロック。続けて `#   <type-name>          : <field>...` を
  並べ、このファイルが含みうる event 型と各型の positional payload 列を
  宣言する **codebook**

未知の top-level key を見た reader は、ファイルが round-trip する形で
`metadata` 配下に保存し、warning を 1 度出すこと。これにより spec 拡張で
新しい top-level key を追加しても古い reader は壊れない (forward-compat)。

Header の値は TOML 基本リテラルを使う:

- `"text"` — UTF-8 文字列。`\` `\"` `\n` `\r` `\t` のエスケープ
- `42` — 整数
- `3.14` / `1e6` — 浮動小数
- `true` / `false` — bool

### codebook field 構文

`# events:` の各行は次の形式:

```
<type-name>          : <field>:<ty>[?] <field>:<ty>[?] ...
```

`<ty>` は `int` / `float` / `str` / `bool` のいずれか。`?` 接尾辞で
optional フィールド。optional 値が欠損のときは body で単独の `-` を書く。

### Canonical codebook

writer は最低限以下を codebook に出力すること (追加は許容):

```
# events:
#   response          : id:int operandum:int? device_time:float?
#   reinforcer_start  : id:int potency:float operandum:int?
#   reinforcer_end    : id:int operandum:int?
#   state_change      : from:str to:str
#   component_change  : from:str to:str
#   phase_enter       : label:str name:str? time:str? location:str? cue:str?
#   phase_exit        : label:str ended_by:str?
#   stimulus_on       : stimulus:str
#   stimulus_off      : stimulus:str
```

行の `timestamp` はセッションの時刻である。`response.device_time` は、機器が
自分の時計で反応に付けた時刻を記録として残す列で、自前の時計を持たない入力では
`-` になる。reader は列の並びをファイル自身の codebook から取るので、ヘッダの
`response` に `device_time` が無いログもそのまま読め、`device_time` は欠損になる。

`phase_exit.ended_by` はフェイズが何で終わったかを表す。値は `experimenter`
(実験者の操作)、`time`・`responses`・`reinforcers` (前もって決めた時間・反応数・
強化子数に達した) で、これ以外の理由には別の語を書いてよい。書き手が記録しない
ときは `-` になる。ヘッダの `phase_exit` に `ended_by` が無いログもそのまま読め、
`ended_by` は欠損になる。

### 拡張: 機器とのポート

ポートにつないだ機器から書くログは、次の拡張の種類も宣言してよい
(canonical ではない)。ポートが切れていた時間と、それで失われた物を表す。
その間もセッションは続く。セッションが終わったかどうかは、ほかのログと同じく
最後の行から分かり、これらの行からは分からない。

```
#   apparatus_disconnected: operation:str host_time:float device_time:float? cause:str connection:str
#   apparatus_reconnected: connection:str host_time:float outage:float
#   apparatus_resumed : device_time:float device_restarted:bool? lost_lines:int?
#   reinforcer_undelivered: id:int operandum:int? reason:str
```

| 種類 | 書かれる時 |
|---|---|
| `apparatus_disconnected` | ポートが失敗した時 |
| `apparatus_reconnected` | ポートを開き直せた時 |
| `apparatus_resumed` | 再接続後の最初の反応が届いた時。その `response` の次の行になる |
| `reinforcer_undelivered` | 強化子の命令を送れなかった時。その `reinforcer_start` より後の行になる |

どの行も起きた時に書くので、後でプログラムが強制終了されてもファイルに残る。

| フィールド | 意味 |
|---|---|
| `connection` | そのポートが運んでいた物。`responses` (反応)、`reinforcers` (強化子の命令)、`both` (両方) |
| `operation` | 失敗した操作。`read` か `write` |
| `host_time` | 行を書いた時点のホストの時計 (秒) |
| `device_time` | 機器自身の時計の時刻。`apparatus_disconnected` ではホストに届いた最後の時刻 (無ければ `-`)、`apparatus_resumed` では再接続後の最初の時刻 |
| `cause` | ポートが出したエラー |
| `outage` | 同じ `connection` の `apparatus_disconnected` の行からの秒数 (ホストの時計) |
| `device_restarted` | 切れている間に機器の時計が始めからになったか (分からなければ `-`) |
| `lost_lines` | 機器が送ったのに届かなかった行の数。機器が行に付ける番号から数える (番号が無い・読んでいないときは `-`) |
| `id`、`operandum` | 対応する `reinforcer_start` と同じ値 |
| `reason` | `disconnected`: ポートが既に切れていて、何も送っていない。`write_failed`: 命令の送信そのものが失敗した。機器に届いている可能性は残る |

**切断のあるログの読み方。**

- `connection` が `responses` か `both` の `apparatus_disconnected` の行から、
  同じ `connection` の `apparatus_reconnected` の行までは、反応を記録できて
  いない区間である。この区間に反応が無いことは、被験体が反応しなかったことを
  意味しない。反応率の計算では、区間の反応と時間の両方を除く。区間をまたぐ
  反応間時間も除く。`apparatus_reconnected` の行が無ければ、区間はログの
  終わりまで続く。
- 機器が、切れている間の反応をためておき、後で送ることがある。その反応の
  `timestamp` は届いた時刻になる。反応した時刻は `device_time` から分かる。
- `connection` が `reinforcers` のときは、反応は普段どおり記録されている。
- `reinforcer_undelivered` の行がある強化子も、ほかと同じく `reinforcer_start` と
  `reinforcer_end` を持ち、セッションの終了条件の数に入る。ただし被験体には
  届いていない (`write_failed` のときは、届いていない可能性がある)。
- ポートが失敗する直前に送った命令は、`reinforcer_undelivered` の行を残さずに
  失われることがある。ホストにはエラーが見えないためである。

行の `timestamp` は、ほかの行と同じくログ自身の時計の時刻である。機器の時計の
ログ (`clock_type = "device"`) では、`apparatus_disconnected` の `timestamp` は
届いた最後の時刻になる。失敗の後、ホストは機器の時計を読めないためである。

### 拡張: 同期パルス

ほかの記録装置 (生理の記録・フォトメトリ・カメラなど) へ機器が同期パルスも
出したセッションのログは、拡張の種類をもう 1 つ宣言してよい。それぞれの装置が
自分の時計でパルスを記録し、2 つの時刻の列から、その装置の時計を機器の時計に
対応づける。

```
#   sync_pulse        : id:int device_time:float?
```

| フィールド | 意味 |
|---|---|
| `id` | パルスを出した側が付けた 1 からの番号。抜けた番号は、出したのに行が届かなかったパルスを表す。機器が再起動すると番号は始めからになる |
| `device_time` | パルスの立ち上がりの時刻。出した機器自身の時計による (時計が無ければ `-`)。対応づけには `timestamp` でなくこの列を使う。ホストの時計のログでは、`timestamp` は行が届いた時刻になる |

パルスの無いログは、この種類を宣言しない。

## Body

Body は純 TSV。JSON もクオートも、TSV の流儀以外のエスケープも入らない。
各行は `timestamp` と `type` の 2 列に始まり、その後ろに codebook が
**宣言した順序**で type ごとの payload 列が続く:

```
<timestamp>\t<type>\t<col1>\t<col2>\t...
```

文字列は TSV-escape する:

| リテラル | wire 上の表現 |
|---|---|
| `\` (バックスラッシュ) | `\\` |
| `\t` (タブ) | `\t` |
| `\n` (改行) | `\n` |
| `\r` | `\r` |
| 単独の `-` | `\-` |

単独の `-` は「欠損」を表し、codebook が optional と宣言した列でのみ
許容される。文字値として 1 文字 `-` を書きたいときは `\-` にエスケープ。

未定義のエスケープ列 (例: `\q`) を見た reader はそのまま 2 文字 `\q` として
保存しなければならない (forward-compat)。これにより将来仕様で新しい
escape を追加しても古い reader は壊れない。producer は逆にこの寛容性に
依存して非標準のエンコードを密輸してはならない。

### 例

```
# OKL v1
# session_name = "demo"
# clock_type = "ManualClock"
# session_start = 0.0
# subject_id = "rat-001"
# experiment_name = "fr_baseline"
# wall_clock_start = "2026-04-27T14:03:11+09:00"
# notes:
#   "operator note"
# meta:
#   dsl = "FR3"
# events:
#   response          : id:int operandum:int? device_time:float?
#   reinforcer_start  : id:int potency:float operandum:int?
#   reinforcer_end    : id:int operandum:int?
#   state_change      : from:str to:str
#   component_change  : from:str to:str
#   phase_enter       : label:str name:str? time:str? location:str? cue:str?
#   phase_exit        : label:str ended_by:str?
#   stimulus_on       : stimulus:str
#   stimulus_off      : stimulus:str
# ---
0.0	state_change	IDLE	RUNNING
0.523	response	1	0	-
1.014	response	2	0	-
1.502	response	3	0	-
1.502	reinforcer_start	1	1.0	0
2.002	reinforcer_end	1	0
```

`column -t -s $'\t' < session.txt` で完全に整列して見える。
`grep '^[0-9]' session.txt | awk -F'\t' '$2=="response"' | wc -l`
で前処理なしに response 数が数えられる。

## ログの区間

ログには、セッションの前の馴化のように、スケジュールの無いフェイズが入ることが
ある。仕様の codebook によれば、`state_change` を記録するログでは、最初に
`RUNNING` になる前と、`FINISHED` か `IDLE` になってから次に `RUNNING` になるまでは、
スケジュールは効いていない。Python の reader は、読んだログをこの決まりで分ける:

- `schedule_sections(log)` は、スケジュールが効いている区間を返す。
  `REINFORCING` と `PAUSED` は区間の中である。
- `phase_sections(log)` は、フェイズを `label`・`context`・`ended_by`・
  `has_schedule` (フェイズの一部でもスケジュールが効いていたか) つきで返す。

どちらの区間も `start_time`・`end_time` と、その中の `events`・`raw_records` を
持つ。境目は時刻ではなく**行の順**で決める。境目では `phase_exit`・`phase_enter`・
`state_change` が同じ時刻に並ぶことが多いためである。スケジュールの区間を始める
`state_change` と終える `state_change` の行は、その区間に含める。

| ログ | 結果 |
|---|---|
| `state_change` の行が無い | `schedule_sections` は全体を 1 つの区間として返し、`start_time` と `end_time` は欠損 (`None`)。`has_schedule` も `None`。書き込み中で、セッションがまだ始まっていないログも同じ読み方になる |
| `state_change` はあるが `RUNNING` にならない | スケジュールの区間は無い |
| スケジュールを何度か走らせた | 1 回ごとに 1 つの区間 |
| セッションが終わっていない | 最後の区間の `end_time` が無い |
| フェイズの行が無い | `phase_sections` は空のリストを返す |
| 閉じていないフェイズ | ログの終わりまで続き、`end_time` が無い。後から別のフェイズに入っても同じ |
| 重なるフェイズ | `phase_exit` は、同じ label の開いている `phase_enter` のうち最も新しいものを閉じる。出来事は、それを囲むすべてのフェイズに属する |
| 何も閉じない `phase_exit` | 区間を作らない |

## クラッシュ耐性

writer は body 行を 1 件ずつ append し、毎回 flush する。
書き込み途中のクラッシュは末尾の `\n` を欠く torn 行を残す。
reader は最後の完全な行までを正典として扱い、torn 行を捨てなければならない。

`BackgroundOklSink` は、前の書き込みの後に溜まった行をまとめて、別のスレッドから
append する。プロセスが強制終了されると、まだ書いていない行は失われ、ファイルは
その手前で終わる。reader の扱いは同じ。

## Schema 進化

### 新しい event 型を追加する

producer は `# events:` codebook に新しい行を追加する。宣言があれば、
その型を知らない reader も行を読める。宣言のない型の行があるファイルは
不正である。リファレンス実装の reader は、default ではその行でエラーになり、
`on_unknown="warn"` か `"skip"` を渡したときだけ読み飛ばす。

### 既存型を削除・改名する

これは破壊的変更。マジックを将来のメジャー版に bump し、reader は
理解できないメジャー版のファイルを拒否すること。

### 既存型に列を追加する

末尾に省略可能な列 (`?`) を足すのは破壊的ではない。reader は列の並びを
ファイル自身の codebook から取るので、古い reader も列数を正しく数え、
古いファイルはその列が欠損として読める。必須の列を足すことと、列の順序を
変えることは破壊的である。

## 適合性 (Conformance)

任意の reader 実装に対する round-trip テスト: 各 event 型を `OklSink`
で書き、結果のファイルを読み戻し、得られた in-memory event オブジェクトが
元と等価であることを確認する。Python リファレンス実装は
`tests/test_format.py::test_*_round_trip` でこれを実施。

加えて適合 reader は:

- LF と CRLF の両方を受容する
- body の空行を skip する
- 先頭が `# OKL v1` でないファイルを拒否する
- codebook に宣言のない `type` の行を拒否する (読み飛ばしは、呼び出し側が求めたときだけ)
- 末尾 `\n` を欠く torn 行を破棄する

## ファイル名規約

producer は `.txt` 拡張子を推奨。base 名の例:
`<session_name>.<YYYYMMDD>.txt` または `<subject_id>.<session_name>.txt`。
複数 session は複数ファイルへ。OKL v1 はファイル内 session 連結を
サポートしない。
