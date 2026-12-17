# Train the "Hey Zehen" wake word (openWakeWord)

ZEHEN wakes on "Hey Zehen" without this, through Vosk, your three recorded samples and a Whisper check. A trained
openWakeWord model is the stronger detector: it was trained on thousands of voices, so it works for everyone,
needs no enrollment, and rarely wakes by mistake. Training takes about 75 to 90 minutes on an L4 (2.5 to 3 hours
on the free T4) and uses only
synthetic voices, so no one's recordings are involved.

## Steps

1. Open the community trainer (MIT licence), pinned to the commit ZEHEN was checked against:
   <https://colab.research.google.com/github/alfiedennen/openwakeword-colab-2026/blob/da4d92a64fadb803d67866075af870e5161fd9eb/train_wakeword.ipynb>
2. **Runtime > Change runtime type**: **L4 GPU** with **High RAM** on Colab Pro, or the free **T4 GPU** (about twice
   as slow, same result).
3. In section **10 · Training config**, the code cell with `TARGET_PHRASE`, set:

   ```python
   TARGET_PHRASE = ['hey zehen', 'hey zay hen', 'hey zayhen', 'hey zehan']
   MODEL_NAME    = 'hey_zehen'
   ```

   The extra spellings teach the voice generator how "Zehen" is said: "zay-hen". In the same cell, raising
   `'n_samples'` from 2000 to 5000 gives more voices to learn from (about 30 minutes more).
4. **Runtime > Run all** and leave the tab open until it finishes.
5. The last cell downloads `hey_zehen.onnx`. Put it in `%USERPROFILE%\.zehen\hey_zehen.onnx` and restart ZEHEN.

On start, ZEHEN fetches openWakeWord's two shared feature models (2.4 MB, checked against the v0.5.1 release by
SHA-256) and listens with the new model. Nothing else changes: a custom phrase from **Settings > Wake word** still
uses your own three samples.

## Tuning

- Too many false wakes: raise `"wake_threshold"` in `%USERPROFILE%\.zehen.json` from `0.5` to `0.6` or `0.7`.
- Missed wakes: lower `"wake_threshold"` to `0.4`, or retrain with `'n_samples'` raised in section 10.
