# Test LSL across two computers

Use this test to assess the local network before connecting sensors. A single-computer simulation exercises the local LSL stack. To test Ethernet or Wi-Fi, run the sender and receiver on separate computers on the same trusted network.

## 1. Start the senders on computer A

Open a terminal in the application folder. Run the command for your system.

| System | Extracted package | Repository clone |
|---|---|---|
| Windows, PowerShell | `./LSL-Bench.exe --broadcast` | `./start.cmd --broadcast` |
| Linux or macOS | `./LSL-Bench --broadcast` | `sh start.sh --broadcast` |

The terminal lists each stream's name, channel count, sampling rate and source ID. The signals are synthetic. Stream names are visible on the network, so choose names distinct from any devices in use.

To customize the signals, append `--config profile.json` to the command. Copy the `config.json` file from a saved simulation to `profile.json` and edit the `senders` list. Each sender uses its configured channels, nominal rate, start offset and frequency error in ppm. The broadcast runs continuously regardless of the original duration or repeat count.

### Measure send-to-read delay

Use `--timed-broadcast` in place of `--broadcast` on A. For one 64-channel, 500 Hz source, run the following from the repository. In an executable package use `./LSL-Bench --timed-broadcast --config profiles/auto.json` or the corresponding Windows executable.

```sh
sh start.sh --timed-broadcast --config examples/processing/auto.json
```

The broadcast reads `senders` and `push_samples`. It ignores the local sweep grid. The probe adds one double-precision submission timestamp to the signal, uses a dedicated ID prefix and confirms the protocol in stream metadata. LSL Bench hides that extra field and labels the source **Timed probe**. Other applications see one more channel, so keep probe names distinct from production signal names.

## 2. Capture on computer B

1. Wait until all senders have started. Launch the application on computer B.
2. Select real signals and search the network. Match the source IDs to those shown on computer A. Leave the pulse channel blank.
3. Set the duration, repeat count and limits. Run the test over Ethernet, then repeat over Wi-Fi with the same settings.
4. If a stream is missing, check the subnet, firewall permissions for LSL, multicast traffic and Wi-Fi client isolation. Ask your network team for help with devices on separate subnets.

## 3. Stop and verify

Finish recording on B. In the terminal on A, press **Ctrl+C** and wait for **LSL broadcast stopped**. Search again on B to verify that the source IDs have disappeared. Each new broadcast generates fresh IDs, so select the streams again after restarting.

## Interpret the results

Sample age is the time of the receiver read minus the acquisition timestamp adjusted to the receiver's clock using LSL. It includes the sender's wait to assemble a chunk, transport, queuing and the read itself. Accuracy depends on the estimated clock offset.

An ordinary broadcast sends only 32-bit signal channels. Its exact send time is unavailable. A timed broadcast uses 64-bit rows. Transit is receiver read time minus the send time mapped with the LSL offset. It includes both endpoint queues, scheduling, library work, network transport and any blocking read. Residual clock offset and asymmetric links can bias the estimate. Start with a zero pull timeout and processing off. Repeat using the intended timeout, block size and workload.

Neither LAN profile supplies a verified sequence counter or reference for reconstruction. Use the single-computer simulation to check those measurements. Physical synchronization across devices remains inconclusive without a common pulse recorded by each device.
