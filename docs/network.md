# Test Wi-Fi or Ethernet

Use two computers on the same network. A local simulation stays on one machine.

1. On the sender, run one command for a 64-channel, 500 Hz test.

   | Linux / macOS | Windows |
   |---|---|
   | `sh start.sh --timed-broadcast --config examples/processing/auto.json` | `.\start.cmd --timed-broadcast --config examples/processing/auto.json` |
   | `./LSL-Bench --timed-broadcast --config profiles/auto.json` | `.\LSL-Bench.exe --timed-broadcast --config profiles/auto.json` |

2. On the receiver, choose **Live LSL → Scan network**, select **Timed probe** and start. If missing, check firewall permissions and Wi-Fi client isolation.
3. Compare **Send to read** over Ethernet and Wi-Fi with identical settings. It includes buffering and clock uncertainty.
4. Choose **Quit** on the receiver. Press **Ctrl+C** on the sender and wait for **LSL broadcast stopped**.

The probe adds a send timestamp. Other LSL applications see one extra channel.
