"""Offline sentence embeddings for the administrator's model comparisons."""
from pathlib import Path


MODEL_ID = 'sbert_minilm'
REPOSITORY = 'sentence-transformers/all-MiniLM-L6-v2'
REVISION = '1110a243fdf4706b3f48f1d95db1a4f5529b4d41'
RESOURCE_DIR = Path(__file__).resolve().parents[1] / '.nlp' / 'minilm' / REVISION
RESOURCE_FILES = (
    'config.json', 'config_sentence_transformers.json', 'modules.json',
    'sentence_bert_config.json', '1_Pooling/config.json', 'tokenizer.json',
    'tokenizer_config.json', 'special_tokens_map.json', 'vocab.txt', 'model.safetensors',
)


def resource_path():
    if (RESOURCE_DIR / 'model.safetensors').is_file():
        path = RESOURCE_DIR
    else:
        from huggingface_hub import snapshot_download

        path = Path(snapshot_download(REPOSITORY, revision=REVISION, local_files_only=True))
    if not all((path / name).is_file() for name in RESOURCE_FILES):
        raise FileNotFoundError('The pinned MiniLM snapshot is incomplete.')
    return path


def load_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(str(resource_path()), device='cpu', local_files_only=True,
                               trust_remote_code=False, model_kwargs={'use_safetensors': True})


class Embeddings:
    """Reuse normalized vectors only within a single comparison run."""

    def __init__(self, model):
        self.model = model
        self.vectors = {}

    def encode(self, texts):
        import numpy as np

        texts = list(texts)
        missing = list(dict.fromkeys(text for text in texts if text not in self.vectors))
        if missing:
            vectors = self._encode_documents(missing)
            self.vectors.update(zip(missing, vectors, strict=True))
        return np.stack([self.vectors[text] for text in texts])

    def _encode_documents(self, documents):
        import numpy as np

        tokenizer = self.model.tokenizer
        limit = self.model.max_seq_length
        available = limit - tokenizer.num_special_tokens_to_add()
        chunk_size = min(224, available)
        chunks, owners, weights = [], [], []
        for index, text in enumerate(documents):
            offsets = tokenizer(text, truncation=False, add_special_tokens=False,
                                return_offsets_mapping=True, verbose=False)['offset_mapping']
            if len(offsets) <= available:
                parts = [(text, max(1, len(offsets)))]
            else:
                parts = []
                for start in range(0, len(offsets), chunk_size):
                    group = offsets[start:start + chunk_size]
                    parts.append((text[group[0][0]:group[-1][1]], len(group)))
            for chunk, weight in parts:
                chunks.append(chunk)
                owners.append(index)
                weights.append(weight)

        # Re-tokenizing a substring can change its length. Fail explicitly if a
        # chunk would be truncated; the comparison must use the full evidence.
        if any(len(ids) > limit for ids in tokenizer(chunks, truncation=False, verbose=False)['input_ids']):
            raise ValueError('A MiniLM document chunk exceeds the model token limit.')
        encoded = self.model.encode(chunks, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        pooled = np.zeros((len(documents), encoded.shape[1]), dtype=np.float64)
        np.add.at(pooled, owners, encoded * np.asarray(weights)[:, None])
        norms = np.linalg.norm(pooled, axis=1, keepdims=True)
        if not np.isfinite(norms).all() or (norms == 0).any():
            raise ValueError('MiniLM produced an invalid document embedding.')
        return pooled / norms
