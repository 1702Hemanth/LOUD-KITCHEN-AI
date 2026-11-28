# Voice Command Reference

## Working no-key commands

The deterministic parser supports these tested patterns:

- `Add two chicken biryanis to order 104`
- `Add one paneer butter masala to order 108`
- `Add three cold coffees to order 105`
- `Mark order 104 ready`
- `Mark order 104 as preparing`
- `Order 104 collected`
- `Show delayed orders`
- `Cancel order 108`
- `Cancel paneer butter masala from order 108`
- `Set order 104 as urgent`
- `Make order 105 high priority`
- `Show kitchen stations`
- `Show biryani station orders`
- `Show beverage station orders`

## Languages

The parser includes known Hindi and Telugu number and item aliases. Browser recognition language is selected in the UI. Cloud transcription is optional and requires server-side credentials.

## Voice modes

1. Browser SpeechRecognition for push-to-talk.
2. MediaRecorder upload for optional OpenAI or Groq transcription.
3. Visible text-command fallback.

Destructive commands require confirmation. Repeating the same command ID returns a duplicate result without applying the mutation twice.
