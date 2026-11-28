# Loud-Kitchen Microphone Acceptance Checklist

Status: **Manual execution required; no physical microphone testing is being claimed by automation.**

For each row, record Actual Result and evidence without recording passwords or API keys.

| Test | Setup | Expected Result | Actual Result |
|---|---|---|---|
| Microphone permission | Open the app in Chrome or Edge and select Start voice command | Browser requests microphone permission; denied permission produces a clear message | Manual |
| Microphone availability | Disconnect or disable audio input | App reports audio-capture/no microphone and preserves text-command fallback | Manual |
| Recognition startup | Allow permission and press Start voice command | Listening state is visible and interim transcript updates | Manual |
| Recognition shutdown | Press the microphone button while active | Recognition stops, streams close, and status becomes idle/stopped | Manual |
| English add | `Add two chicken biryanis to order 104` | Parses existing/new order correctly and requires no duplicate order retry | Manual |
| English cancel item | `Remove masala dosa from order 104` | Requests item cancellation confirmation only | Manual |
| English whole cancel | `Cancel order 104` | Requests whole-order confirmation, never item-only cancellation | Manual |
| Telugu native | `ఆర్డర్ 104 క్యాన్సిల్ చేయి` | Cancellation intent and order 104 are recognized | Manual |
| Telugu native add | `రెండు చికెన్ బిర్యానీలు యాడ్ చేయి` | Quantity and item intent recognized; missing order yields clarification | Manual |
| Hindi native | `ऑर्डर 104 कैंसल करो` | Cancellation intent and order 104 are recognized | Manual |
| Hindi native add | `दो चिकन बिरयानी जोड़ो` | Quantity and item intent recognized; missing order yields clarification | Manual |
| Romanized Telugu add | `Rendu chicken biryani add cheyyi order 104 ki` | Adds two chicken biryanis to 104 or reports unavailable/ambiguous item | Manual |
| Romanized Hindi add | `Do chicken biryani order 104 mein add karo` | Adds quantity two to 104 | Manual |
| Mixed-language | `Order 104 ki two chicken biryani add cheyyi` | Intent, quantity, and order number are extracted | Manual |
| Kitchen noise | Run in a noisy kitchen and speak at normal distance | No speech or service errors should silently execute a destructive action | Manual |
| Interim result | Speak slowly | Interim text is shown but no backend command executes until final transcript | Manual |
| Final result | Finish a valid spoken command | One command is sent once with one command ID | Manual |
| Recognition callback repeat | Repeat/recognize the same final transcript twice | Duplicate callback does not duplicate database or order changes | Manual |
| `no-speech` error | Remain silent | No-speech message appears and text fallback remains usable | Manual |
| `network` error | Block browser speech service | Network error appears and text fallback remains usable | Manual |
| Unsupported browser | Use unsupported browser | App states speech recognition is unavailable and text commands remain usable | Manual |
| Unsupported language | Request a browser language/provider not available | App provides language support feedback rather than silent fallback | Manual |

## Optional Cloud Transcription

The `/api/voice/transcribe` endpoint remains optional. `demo` or missing credentials must return a clear 503-style configuration response. Do not place provider keys in browser code or reports.
