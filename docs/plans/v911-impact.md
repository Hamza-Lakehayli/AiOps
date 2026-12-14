# V9.1.1 — Answer impact questions with scoped observations and inference

Baseline `6382a8c`. The question “Quel impact ?” returned a generic finding and
an unrelated check when the selected provider had no credentials.

1. Distinguish HTTP probes, application observations and machine metrics.
   Show numerator, denominator, measurement window, latest sample and confirmed
   recovery separately. Never convert samples to customers or downtime.
2. Compose a conditional interpretation of user impact and a discriminating
   read-only question with the selected model. Use categorical context only.
   Reject unsupported output; retain the measured answer and explicit reason.
3. Prefer configured NVIDIA or local Qwen when the key is absent. Preserve
   explicit offline choice. Report real provider, status and elapsed time.
4. Check the original 14/21 case, missing and contradictory evidence, scoped
   prompts, fallback, conversation history and actual browser inference.
