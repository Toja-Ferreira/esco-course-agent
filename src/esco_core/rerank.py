"""Qwen3-Reranker-4B over a first-stage shortlist (profile course_lines_rerank).

Copied from esco-skill-linker @ 35512d061d2e748450c2a0f3475ea258d82bfaa4,
src/retrieval/rerank.py (TASK, RerankerSpec "qwen3-4b", CausalYesNoReranker,
rerank_at_depth). Changes from the linker:
  - only the causal yes/no path and the one checkpoint the profile uses;
  - the model revision is pinned, and the weights are only read locally
    (local_files_only): a missing model fails at load time (the agent then
    falls back) instead of downloading 7.6 GB on the server;
  - an optional local directory (LINKER_RERANKER_PATH) instead of the HF cache;
  - no progress bar or sanity_check printout.
Scoring (prompt, token ids, batching by length, fp16, max length) is unchanged.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

TASK = ("Given a course learning outcome or occupation description, judge "
        "whether the skill or knowledge concept is one it teaches or requires")


@dataclass(frozen=True)
class RerankerSpec:
    key: str
    hf_name: str
    revision: str
    max_length: int = 1024


QWEN3_4B = RerankerSpec(key="qwen3-4b", hf_name="Qwen/Qwen3-Reranker-4B",
                        # HF refs/main on the linker machine when its fixture was made
                        revision="22e683669bc0f0bd69640a1354a6d0aebcfeede5")
RERANKERS = {"qwen3-4b": QWEN3_4B}


class CausalYesNoReranker:
    """Scores pairs with a causal LM asked to answer yes or no: the score is the
    probability of "yes" against "no" at the final position (see the linker)."""

    PREFIX = (
        "<|im_start|>system\nJudge whether the Document meets the "
        "requirements based on the Query and the Instruct provided. Note that "
        "the answer can only be \"yes\" or \"no\".<|im_end|>\n"
        "<|im_start|>user\n"
    )
    SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"

    def __init__(self, spec: RerankerSpec, device: str = "cuda", batch_size: int = 16,
                 fp16: bool = True, task: str = TASK, path: str | None = None):
        self.spec = spec
        self.device = device
        self.batch_size = batch_size
        self.fp16 = fp16
        self.task = task
        self.path = path
        self._tok = None
        self._model = None
        self._yes = None
        self._no = None
        self._logits_kw = None

    def load(self) -> "CausalYesNoReranker":
        if self._model is not None:
            return self
        import inspect

        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        src = self.path or self.spec.hf_name
        kw = {} if self.path else {"revision": self.spec.revision}
        self._tok = AutoTokenizer.from_pretrained(src, padding_side="left",
                                                  local_files_only=True, **kw)
        self._model = AutoModelForCausalLM.from_pretrained(
            src, torch_dtype=torch.float16 if self.fp16 else torch.float32,
            local_files_only=True, **kw,
        ).to(self.device).eval()
        params = inspect.signature(self._model.forward).parameters
        self._logits_kw = next((k for k in ("logits_to_keep", "num_logits_to_keep")
                                if k in params), None)
        self._yes = self._tok.convert_tokens_to_ids("yes")
        self._no = self._tok.convert_tokens_to_ids("no")
        if self._yes is None or self._no is None:
            raise RuntimeError(f"no 'yes'/'no' token ids for {self.spec.hf_name}")
        return self

    def _format(self, query: str, doc: str) -> str:
        return (f"{self.PREFIX}<Instruct>: {self.task}\n"
                f"<Query>: {query}\n<Document>: {doc}{self.SUFFIX}")

    def score_pairs(self, pairs: Sequence[tuple[str, str]]) -> list[float]:
        if not pairs:
            return []
        import torch

        self.load()
        texts = [self._format(q, d) for q, d in pairs]
        # Similar lengths share a batch (padding is to the longest); order restored.
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        scores = [0.0] * len(texts)
        with torch.no_grad():
            for i in range(0, len(order), self.batch_size):
                idx = order[i:i + self.batch_size]
                enc = self._tok([texts[j] for j in idx], return_tensors="pt", padding=True,
                                truncation=True, max_length=self.spec.max_length).to(self.device)
                kw = {self._logits_kw: 1} if self._logits_kw else {}
                logits = self._model(**enc, **kw).logits[:, -1, :]
                pair = torch.stack([logits[:, self._no], logits[:, self._yes]], dim=1).float()
                vals = torch.log_softmax(pair, dim=1)[:, 1].exp().tolist()
                for j, v in zip(idx, vals):
                    scores[j] = float(v)
                del enc, logits, pair
        return scores


def rerank_at_depth(first_stage: Sequence[str], scores: Mapping[str, float],
                    depth: int) -> list[str]:
    """Reorder the top `depth` by reranker score; the rest keep first-stage order."""
    head = list(first_stage[:depth])
    tail = list(first_stage[depth:])
    head.sort(key=lambda d: -scores.get(d, float("-inf")))
    return head + tail
