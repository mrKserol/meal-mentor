"""Optional local semantic retrieval shared by nutrition catalogs."""

import logging

from app.core.config import NUTRITION_ENABLE_SEMANTIC

logger = logging.getLogger(__name__)


class SemanticSearch:
    def __init__(self, rows):
        self.rows = rows
        self.model = None
        self.embeddings = None
        self.failed = False

    def search(self, query, *, limit=1, threshold=0.6):
        if not self.rows or self.failed or not NUTRITION_ENABLE_SEMANTIC:
            return []
        try:
            from sentence_transformers import SentenceTransformer, util

            if self.embeddings is None:
                self.model = SentenceTransformer("all-MiniLM-L6-v2")
                self.embeddings = self.model.encode([label for _, label in self.rows], convert_to_tensor=True)
            encoded = self.model.encode(query, convert_to_tensor=True)
            scores = util.pytorch_cos_sim(encoded, self.embeddings)[0]
            values, indices = scores.topk(min(limit, len(self.rows)))
            return [
                (self.rows[int(index)][0], float(value))
                for value, index in zip(values, indices)
                if float(value) >= threshold
            ]
        except Exception as exc:
            self.failed = True
            logger.warning("Semantic nutrition search unavailable: %s", exc)
            return []
