# ログの書き方と読み方

:gb: [English](../en/api.md)

- **`OklSink`** は、空のファイルの先頭にヘッダを 1 度だけ書き、その後は出来事 1 つにつき 1 行を書きます。2 度目のヘッダと、ヘッダより前の出来事は受け付けません。`write_phase_enter` / `write_phase_exit` で、馴化・ベースライン・消去・テストなどのフェイズを 1 つのログの中に印せます。終わりに `ended_by` を渡すと、フェイズが何で終わったか (`"experimenter"`・`"time"`・`"responses"`・`"reinforcers"`) が残り、`PhaseMarker.ended_by` として読み戻せます。`write_stimulus_on` / `write_stimulus_off` は、刺激の提示の始まりと終わりを、どの理論での役割 (遅延条件づけの CS や US など) も名指さずに記録します。`write_apparatus_disconnected`・`write_apparatus_reconnected`・`write_apparatus_resumed`・`write_reinforcer_undelivered` は、機器とのポートが切れていた時間と、送れなかった強化子を記録します。これらの種類は拡張で、`write_header` に `codebook=APPARATUS_CODEBOOK` を渡すと宣言されます ([切断のあるログの読み方](format.md#拡張-機器とのポート))。`write_custom` は、ヘッダで宣言したそれ以外の種類の行を 1 つ書きます。例は `SYNC_PULSE_CODEBOOK` の `sync_pulse` です ([同期パルス](format.md#拡張-同期パルス))。このパッケージが定める `EventSink` プロトコルを実装しているため、セッションの出来事を出す OperantKit のプログラムはどれもこれを通して書けます。
- **`BackgroundOklSink`** は、同じファイルを専用のスレッドから書きます。反応の読み取りと強化子の提示を 1 つのループで行うプログラムのためのものです。ディスクが混むと 1 回の書き込みに数百ミリ秒かかることがあり、`OklSink` ではその間ループも待ちます。書き込みに失敗したとき (空き容量がないなど) は、行を手元に残して、書けるようになってから書き、`on_failure` / `on_recovery` に知らせます。`with` で使うか、最後に `close()` を呼んでください。`close()` は最後の行が書けるまで待ち、書けない行が残れば例外を出します。プロセスが強制終了されると、まだ書いていない行は失われます。
- **`read_log` / `iter_records`** は、ログを型付きの出来事 (`ResponseEvent`・`ReinforcerStartEvent` など) として読み戻します。刺激の提示と、ポートについての行は `raw_records` に残ります。ヘッダに宣言のない種類の行は `KeyError` になります。読み飛ばすときは `on_unknown="warn"` (警告する) か `"skip"` を渡します。存在しないパスを渡すと `FileNotFoundError` になり、空のファイルは出来事のないログとして読みます。
- **`session_recorder.format`** は、`SessionEvent` と OKL v1 の wire format の間の正典のシリアライザです。
- **`session_recorder.medpc`** は、MED-PC IV / V のデータファイル (FORMAT 1 Annotated、FORMAT 4 Stripped with Variable Identification) を OKL のログに変換します。
- **[形式の資料](format.md):** session-recorder はセッションの出来事を保存するための正典の wire format を持ちます。このページはその言語に依存しないスキーマの資料です。
