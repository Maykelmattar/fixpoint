"""SemCoder's opt-in CRUXEval prompts and generation extraction."""


def _quote_normalize(value):
    return value.replace("'", '"')


def make_input_prompt(code, output):
    code, output = _quote_normalize(code), _quote_normalize(output)
    return (
        "Deduce the Semantic Constraints: You are given a Python program and its expected output. Find one input "
        "such that executing the program with the input leads to the given output. Complete the assertion with one "
        "such input in between [ANSWER] and [/ANSWER].\n\nPYTHON]\n"
        f"{code}\nassert f(??) == {output}\n[/PYTHON]\n\n[MONOLOGUE]\n"
    )


def make_output_prompt(code, input_value):
    code, input_value = _quote_normalize(code), _quote_normalize(input_value)
    annotated_code = "\n".join(
        f"{line}  # [L{i + 4}]" if line.strip() else line
        for i, line in enumerate(code.splitlines())
    )
    return (
        "Simulate the Execution: You are given a Python function and an assertion containing a function input. "
        "Complete the assertion containing the execution output corresponding to the given input in [ANSWER] and "
        "[/ANSWER] tags.\n\n[PYTHON]\n"
        f"{annotated_code}\nassert f({input_value}) == ??\n[/PYTHON]\n[MONOLOGUE]\n"
    )


def extract(generation, mode):
    start = generation.rfind("\nANSWER]")
    if start >= 0:
        answer = generation[start + len("\nANSWER]") :]
    elif "[ANSWER]" in generation:
        answer = generation[generation.rfind("[ANSWER]") + len("[ANSWER]") :]
    else:
        answer = generation
    end = answer.rfind("[/ANS")
    if end >= 0:
        answer = answer[:end]
    if "==" in answer:
        sides = answer.split("==")
        answer = sides[0] if mode == "input" else sides[1]
    if "assert" in answer:
        answer = answer.split("assert", 1)[1]
    return answer.strip().replace('"', "'")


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
