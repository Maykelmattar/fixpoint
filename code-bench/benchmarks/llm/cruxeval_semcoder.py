"""SemCoder's opt-in CRUXEval prompts and generation extraction."""


def _quote_normalize(value):
    return value.replace("'", '"')


def make_input_prompt(code, output):
    code, output = _quote_normalize(code), _quote_normalize(output)
    return (
        "Deduce the Semantic Constraints: You are given a Python program and its expected output. Find one input "
        "such that executing the program with the input leads to the given output. Complete the assertion with one "
        "such input in between [ANSWER] and [/ANSWER].\nPYTHON]\n"
        f"{code}\nassert f(??) == {output}\n[/PYTHON]\n\n[MONOLOGUE]\n"
    )


def make_output_prompt(code, input_value):
    code, input_value = _quote_normalize(code), _quote_normalize(input_value)
    lines = code.split("\n")
    for i, line in enumerate(lines, 1):
        if line.strip() != "":
            lines[i - 1] = f"{line} # [L{i + 4}]"
    annotated_code = "\n".join(lines)
    return (
        "Simulate the Execution: You are given a Python function and an assertion containing a function input. "
        "Complete the assertion containing the execution output corresponding to the given input in [ANSWER] and "
        "[/ANSWER] tags.\n[PYTHON]\n"
        f"{annotated_code}\nassert f({input_value}) == ??\n[/PYTHON]\n[MONOLOGUE]\n"
    )


def extract(raw, mode):
    """Verbatim port of ARiSE-Lab/SemCoder@edc4ad39 experiments/process_cruxeval.py (raw = prompt + generation)."""
    if "\nANSWER]" in raw:
        start = raw.rfind("ANSWER]") + len("ANSWER]")
    else:
        start = raw.rfind("[ANSWER]") + len("[ANSWER]")
    end = raw.rfind("[/ANS")
    if start == -1:
        start = 0
    if end == -1 or end < start:
        end = len(raw)
    answer = raw[start:end]
    if mode == "output":
        if "==" in answer:
            answer = answer.split("==")[1].strip()
        if "assert" in answer:
            answer = answer.split("assert")[1].strip()
    else:
        if "==" in answer:
            answer = answer.split("==")[0].strip()
        if "assert" in answer:
            answer = answer.split("assert")[1].strip()
    return answer.replace('"', "'")


def install(inference_dir):
    import sys

    sys.path.insert(0, inference_dir)
    from tasks.input_prediction import InputPrediction
    from tasks.output_prediction import OutputPrediction

    def input_prompt(self, doc):
        return make_input_prompt(doc["code"], doc["output"])

    def output_prompt(self, doc):
        return make_output_prompt(doc["code"], doc["input"])

    InputPrediction.get_prompt = input_prompt
    OutputPrediction.get_prompt = output_prompt
