"""Model-neutral, single-use session. No credentials or network by default.

Adapter(messages, max_output) returns (action, input_tokens, output_tokens).
count(messages) must bound the entire provider input, including tool schemas.
Only use adapters that enforce the supplied output ceiling. Usage includes
reasoning tokens. Never infer provider usage from text length.
"""
import json


class Session:
    def __init__(self, model, count, budget, max_output, turns=3):
        if any(type(n) is not int or n < 1 for n in (budget, max_output, turns)):
            raise ValueError("positive integer budgets required")
        self.model, self.count = model, count
        self.budget, self.max_output, self.turns = budget, max_output, turns
        self.calls = []
        self.started = False

    def run(self, prompt, search=None, max_level=1):
        """Supply a scoped search callback only for data approved for disclosure."""
        if self.started:
            raise RuntimeError("session already used")
        if type(max_level) is not int or max_level not in range(5):
            raise ValueError("invalid disclosure ceiling")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("empty prompt")
        self.started = True
        messages = [{"role": "user", "content": prompt}]
        spent = 0

        def finish(status, answer=None):
            return dict(status=status, answer=answer, usage=spent, calls=self.calls.copy())

        for turn in range(self.turns):
            estimate = self.count(messages)
            if type(estimate) is not int or estimate < 1:
                raise ValueError("invalid input bound")
            cap = min(self.max_output, self.budget - spent - estimate)
            if cap < 1:
                return finish("budget")
            record = dict(input_bound=estimate, cap=cap, input=None, output=None)
            self.calls.append(record)
            try:
                action, inp, out = self.model(messages, cap)
            except Exception:
                spent = None
                return finish("adapter_error")
            if any(type(n) is not int or n < 0 for n in (inp, out)):
                spent = None
                return finish("unmetered")
            record.update(input=inp, output=out)
            spent += inp + out
            if inp > estimate or out > cap:
                return finish("bound_exceeded")
            if not isinstance(action, dict):
                return finish("invalid_action")
            if set(action) == {"answer"} and isinstance(action["answer"], str) and action["answer"].strip():
                return finish("answered", action["answer"])
            if set(action) != {"search", "level"} or not isinstance(action["search"], dict):
                return finish("invalid_action")
            level = action["level"]
            if search is None or type(level) is not int or not 1 <= level <= max_level:
                return finish("denied")
            if turn + 1 == self.turns:
                return finish("turn_limit")
            try:
                result = search(action["search"], level=level)
                messages.extend([dict(role="assistant", content=json.dumps(action, ensure_ascii=False)),
                                 dict(role="tool", content=json.dumps(result, ensure_ascii=False))])
            except (ValueError, KeyError, TypeError):
                return finish("invalid_search")
        return finish("turn_limit")
