"""Pack-skeleton pre-tokenizer for NCM: token-name <-> integer id.

Vocabulary is built from the 71 real pack.yml files (need keys, artifact
kinds, schema flags, quantized values) and stored in a JSON file.
"""
import json

from tokenization.tokenizer import Tokenizer


class PackTokenizer(Tokenizer):
    vocab_size = 128
    pad_token_id = 127
    eos_token_id = 126
    bos_token_id = 125
    blank_token_id = 0
    seq_len = 64
    prompt_len = 2

    @classmethod
    def from_config(cls, config):
        obj = cls()
        with open(config.vocab, encoding="utf-8") as f:
            names = json.load(f)
        obj.id_to_name = {i: n for i, n in enumerate(names)}
        obj.name_to_id = {n: i for i, n in enumerate(names)}
        return obj

    def encode(self, text):
        # comma-separated token names -> ids, padded to seq_len
        ids = [self.name_to_id[t] for t in text.split(",")
               if t in self.name_to_id]
        return (ids + [self.pad_token_id] * self.seq_len)[:self.seq_len]

    def decode(self, ids, skip_special_tokens=False):
        out = []
        for i in ids:
            i = int(i)
            if i >= len(self.id_to_name):
                continue
            if skip_special_tokens and i in (self.pad_token_id,
                                             self.eos_token_id,
                                             self.bos_token_id):
                continue
            out.append(self.id_to_name[i])
        return ",".join(out)
