"""Build display translations locally. No patient data or network calls are used."""
import ast
import json
import os
from pathlib import Path
import pickle
import re
import time

import ctranslate2
import sentencepiece

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "ko_translations.json"
MODEL = ROOT / ".cache" / "translation_model" / "en_ko"
NUMBERS = re.compile(r"\d+(?:[./]\d+)*|[½¼¾⅓⅔⅛⅜⅝⅞]")


def main():
    recipes = {}
    for path in sorted((ROOT / "final_target_items").glob("*.pkl")):
        with path.open("rb") as source:
            recipes.update({item[0]: item for item in pickle.load(source)})
    titles, ingredients, steps = set(recipes), set(), set()
    for item in recipes.values():
        directions = ast.literal_eval(item[3]) if isinstance(item[3], str) else item[3]
        groups = ast.literal_eval(item[4]) if isinstance(item[4], str) else item[4]
        steps.update(str(step) for step in directions)
        for group, entries in groups.items():
            if group:
                ingredients.add(str(group))
            ingredients.update(str(entry[0]) for entry in entries)
    ordered = list(dict.fromkeys(sorted(titles) + sorted(ingredients) + sorted(steps)))
    ordered = [text for text in ordered if re.search(r"[A-Za-z]", text)]
    DEST.parent.mkdir(parents=True, exist_ok=True)
    saved = json.loads(DEST.read_text(encoding="utf-8")) if DEST.exists() else {
        "version": 1, "method": "Argos en-ko 1.1 / CTranslate2 CPU; unreviewed display translation",
        "source": "https://github.com/argosopentech/argospm-index", "texts": {},
    }
    todo = [text for text in ordered if text not in saved["texts"]]
    tokenizer = sentencepiece.SentencePieceProcessor(model_file=str(MODEL / "sentencepiece.model"))
    translator = ctranslate2.Translator(str(MODEL / "model"), device="cpu", compute_type="int8", intra_threads=4)

    def translate_batch(texts):
        encoded = [tokenizer.encode(text, out_type=str) for text in texts]
        outputs = translator.translate_batch(encoded, beam_size=2, max_batch_size=24,
                                              max_input_length=0, max_decoding_length=768)
        return [tokenizer.decode(output.hypotheses[0]) for output in outputs]

    def preserve_numbers(source, translated):
        if NUMBERS.findall(source) == NUMBERS.findall(translated):
            return translated
        # Translate only the intervening text if a model drops or changes a quantity.
        parts = re.split(r"(\d+(?:[./]\d+)*|[½¼¾⅓⅔⅛⅜⅝⅞])", source)
        targets = [i for i, part in enumerate(parts) if i % 2 == 0 and re.search(r"[A-Za-z]", part)]
        for i, result in zip(targets, translate_batch([parts[i] for i in targets])):
            parts[i] = NUMBERS.sub("", result)
        return " ".join(part for part in parts if part)

    started = time.monotonic()
    print(f"Public recipe strings: {len(ordered)}; remaining: {len(todo)}", flush=True)
    for offset in range(0, len(todo), 24):
        batch = todo[offset:offset + 24]
        clean = [re.sub(r"\$template\d+\$", "[unknown ingredient]", text) for text in batch]
        outputs = translate_batch(clean)
        for source, original_clean, translated in zip(batch, clean, outputs):
            saved["texts"][source] = preserve_numbers(original_clean, translated)
        if offset % 240 == 0 or offset + 24 >= len(todo):
            saved["count"] = len(saved["texts"])
            saved["total"] = len(ordered)
            temporary = DEST.with_suffix(".tmp")
            temporary.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
            os.replace(temporary, DEST)
            print(f"Translated {saved['count']}/{len(ordered)}; elapsed {time.monotonic() - started:.0f}s", flush=True)


if __name__ == "__main__":
    main()
