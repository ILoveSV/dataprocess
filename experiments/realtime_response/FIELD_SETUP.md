# SyncDAQ field monitor

This deployment package contains no TDMS recordings. It does not call DAQmx,
connect to the cDAQ, or configure SyncDAQ. The dashboard binds to loopback.
Choose the correct per-record background; do not assume a quiet-looking prefix
is background.

## Check the output without reading waveform samples

Run in PowerShell at the extracted package directory:

```powershell
.\experiments\realtime_response\syncdaq_probe.ps1 -Path D:\data
```

This checks process version and file metadata. If the operator explicitly
approves a concurrent inspection of a selected test file, use:

```powershell
.\experiments\realtime_response\syncdaq_probe.ps1 -Path 'D:\data\record.tdms' -SegmentHeaders
```

The second form opens a shared read-only handle, reads only TDMS 28-byte
lead-ins, never writes the file, and skips waveform bytes. Observe whether
`ProvenDataSegments` advances **after** catching up with already written
segments. File growth alone does not establish readability. If sharing is
denied, do not change SyncDAQ settings during an acquisition. Use a separate
test, or use completed short files if that is how SyncDAQ exports.

## Start the dashboard

Use an isolated 64-bit Python 3.13 environment. Verify the experimental
computer already has Python before scheduling this. Creating an environment
and installing dependencies are separate operator actions, to be done after
the measurement session, not during acquisition.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r experiments/realtime_response/field_requirements.txt
.\.venv\Scripts\python.exe -B -m experiments.realtime_response.dashboard --no-open --port 8876
```

Open `http://127.0.0.1:8876` on the experimental computer. For an authorized
SSH tunnel, keep the service listening only on loopback and use the **same**
port on both ends:

```powershell
ssh -N -L 8876:127.0.0.1:8876 administrator@192.168.43.38
```

Then open `http://127.0.0.1:8876` locally; only dashboard traffic goes through
the tunnel. The path selected in the UI must still be the **experimental
computer's** path. Do not mirror the full-rate waveform across the network.

## Acceptance in a short, separate test

1. Record the SyncDAQ version/configuration and keep SyncDAQ as the only DAQ
   owner. Confirm its output file grows and complete segment counts advance.
2. Choose **实时跟随 TDMS 写入**. Leave the capture path blank to wait for the
   one growing TDMS in `D:\data`, or enter a specific file. Provide a
   same-device known reference file or a separately confirmed quiet prefix.
   For the TC2 pump profile also mark a known powered-STOP prefix.
3. Mark two or more independently timed source changes. Obtain an event
   **while recording is still active**; record read arrival time and decision
   time separately. Record any SyncDAQ warnings, sample gaps, compute backlog,
   and unavoidable final withheld tail. No disk sharing test is permission to
   change the acquisition configuration.
4. Once the run stops, use ordinary replay on the completed file. Compare
   common decisions and window timestamps and account for the final tail.
   A pass on a stored file is not by itself a real-machine online pass.

### Log the acceptance evidence (portable package)

For this short test, run the journal **instead of** a second dashboard reader.
Use a PowerShell in the extracted package. Replace the example filename with
the new test TDMS after SyncDAQ creates it. A pump test must start with 20 s of
operator-confirmed powered STOP before pressing RUN. The example uses that
known prefix for both calibrations; change it only if the actual protocol differs.

```powershell
$record = 'D:\data\short-test.tdms'
$journal = Join-Path $PWD 'syncdaq-field-test.jsonl'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
.\runtime\python.exe -B -m experiments.realtime_response.verify_syncdaq capture $record --journal $journal --background-prefix 20 --pump-stop-prefix 20 --pump-model .\analysis\realtime_response_v02\pump_tc2_20261111.json --wall-seconds 60
```

After the monitor has had time to observe the change, but **while SyncDAQ is
definitely still recording**, record a local-machine UTC time in a second
PowerShell with `[DateTimeOffset]::UtcNow.ToString('o')`. Keep the result.
Use `Get-Content -LiteralPath .\syncdaq-field-test.jsonl -Tail 8` in the
package directory to inspect the latest entries without opening the TDMS.
Stop the short SyncDAQ test normally, then stop the journal with Ctrl+C or
wait for its time limit. Once the TDMS is finished, compare it using that
timestamp (not a timestamp taken after stopping the writer):

```powershell
$active = '2026-12-03T04:12:35.1234567+00:00' # Replace with actual marker
.\runtime\python.exe -B -m experiments.realtime_response.verify_syncdaq compare $record --journal $journal --known-still-recording-utc $active
```

Check that readable time advanced after initial catch-up, that the expected
rule matched before the known-active marker, and that matched windows equal
live windows. Offline-only windows can include both the held tail and a
portion not reached before stopping the monitor. This small journal records
timestamps, rule names and per-window digests, not waveform data. If a reader
fails, keep the journal and do not change the acquisition software mid-test.

The first live implementation expects one synchronous waveform group, 400
kSa/s, already-scaled float64 voltages. It rejects other layouts and never
fills gaps with zeros. No automatic rollover, late-join skip, calibrated
end-to-end latency, or unqualified source attribution is claimed.
