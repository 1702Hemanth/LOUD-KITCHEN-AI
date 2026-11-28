import { describe, expect, it } from "vitest";
import {
  getSpeechRecognitionLanguage,
  getSpeechRecognitionErrorMessage
} from "./voice";

describe("browser speech recognition integration", () => {
  it("maps supported UI languages to browser recognition locales", () => {
    expect(getSpeechRecognitionLanguage("en-IN")).toBe("en-IN");
    expect(getSpeechRecognitionLanguage("te-IN")).toBe("te-IN");
    expect(getSpeechRecognitionLanguage("hi-IN")).toBe("hi-IN");
  });

  it("falls back safely for an unsupported locale", () => {
    expect(getSpeechRecognitionLanguage("fr-FR")).toBe("en-IN");
  });

  it("provides clear microphone and recognition errors", () => {
    expect(getSpeechRecognitionErrorMessage("not-allowed")).toContain("permission");
    expect(getSpeechRecognitionErrorMessage("audio-capture")).toContain("microphone");
    expect(getSpeechRecognitionErrorMessage("network")).toContain("unavailable");
  });
});
