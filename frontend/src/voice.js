export const SPEECH_RECOGNITION_LANGUAGES = {
  "en-IN": "English (India)",
  "te-IN": "Telugu (India)",
  "hi-IN": "Hindi (India)"
};

export function getSpeechRecognitionLanguage(language) {
  return SPEECH_RECOGNITION_LANGUAGES[language] ? language : "en-IN";
}

export function getSpeechRecognitionErrorMessage(error) {
  const messages = {
    "not-allowed": "Microphone or speech recognition permission was denied. Check browser permissions or type a command.",
    "service-not-allowed": "Browser speech recognition is unavailable. Try again later or type a command.",
    "no-speech": "No speech was detected. Try again or type a command.",
    "audio-capture": "No microphone was available. Check your microphone or type a command.",
    "network": "The browser speech recognition service is unavailable. Check your connection or type a command."
  };
  return messages[error] || `Speech recognition failed (${error}). Try again or type a command.`;
}
