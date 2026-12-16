LSL Bench

Extract the package to a writable local folder.
Open LSL-Bench.exe on Windows or run ./LSL-Bench in a terminal on Linux or macOS.
If needed, run chmod +x LSL-Bench on Linux or macOS to restore execute permission.

Keep the terminal open. If the browser does not open, copy the local address from the terminal.
For real signals, start the senders on the same trusted network and verify names, rates and channels.
For a two-computer network test with --timed-broadcast or --broadcast, see network.md.
Select Synchronization or Stress test and press Start test.
Time per update is simulated work in milliseconds for one sender. Try 1 5 10 for three tests.
The timing diagram explains the measurements. The report compares targets with the first run and retry.
Use Edit targets to change the read and result deadlines. The default uses 15 and 25 ms.
Use 250 / 500 ms checks the newest sample at each read and the absolute peak for completed results.
Reports > One-page summary updates the comparison for saved runs without changing their verdicts.
To test a specific problem, open More settings and Simulate a problem.
See reconstruction.md for examples and the changes tested on retry.

Under Settings, choose Import JSON to try the earlier profiles.
Compare auto.json with recorder.json for blocking reads. Compare slow.json and batched.json for queue growth.
Use online.json, polling.json and overrun.json for sliding windows. drift.json injects a clock error.
Use the power button in the app to quit, or stop the test and press Ctrl+C in the terminal.
Closing only the browser tab leaves LSL Bench running.

Review the report and your organization's data sharing policy before sending results.
Keep the licenses folder with the application when redistributing the package.
