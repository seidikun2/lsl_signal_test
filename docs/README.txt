LSL Bench

Extract the package to a writable local folder.
Open LSL-Bench.exe on Windows or run ./LSL-Bench in a terminal on Linux or macOS.
If needed, run chmod +x LSL-Bench on Linux or macOS to restore execute permission.

Keep the terminal open. If the browser does not open, copy the local address from the terminal.
For real signals, start the senders on the same trusted network and verify names, rates and channels.
For a two-computer network test with --timed-broadcast or --broadcast, see network.md.
Start with Guided simulation. Choose Process a sliding window, then Load example and Start test.
Set the window length, the interval between new chunks and the time one update takes.
Try Can the consumer keep up? to compare the original test with a retry after overload.
Read the visual result first. Expand Measurements for the values and graphs.
See reconstruction.md for the examples and retry methods.

Under Settings, choose Import JSON to try the earlier profiles.
Compare auto.json with recorder.json for blocking reads. Compare slow.json and batched.json for queue growth.
Use online.json, polling.json and overrun.json for sliding windows. drift.json injects a clock error.
Use the power button in the app to quit, or stop the test and press Ctrl+C in the terminal.
Closing only the browser tab leaves LSL Bench running.

Review the report and your organization's data sharing policy before sending results.
Keep the licenses folder with the application when redistributing the package.
