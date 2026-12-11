"""Ningún subprocess.run directo dentro de una función async.

Un git clone/push que espera a GitHub congela el event loop: /health deja de
responder, la sonda de vida reinicia el pod y la operación en segundo plano
queda huérfana. Dentro de async def se usa
`await asyncio.to_thread(subprocess.run, ...)`.
"""
import ast
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
BLOCKING = {"run", "call", "check_call", "check_output"}


def blocking_calls(tree):
    found = []

    def visit(node, in_async):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.AsyncFunctionDef):
                visit(child, True)
            elif isinstance(child, (ast.FunctionDef, ast.Lambda)):
                visit(child, False)
            else:
                if (in_async and isinstance(child, ast.Call)
                        and isinstance(child.func, ast.Attribute)
                        and child.func.attr in BLOCKING
                        and isinstance(child.func.value, ast.Name)
                        and child.func.value.id == "subprocess"):
                    found.append(child.lineno)
                visit(child, in_async)

    visit(tree, False)
    return found


class NoBlockingSubprocessTests(unittest.TestCase):
    def test_async_functions_do_not_call_subprocess_directly(self):
        offenders = []
        for path in sorted(APP.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            offenders += [f"{path.relative_to(APP.parent)}:{line}" for line in blocking_calls(tree)]
        self.assertEqual(offenders, [], "usa await asyncio.to_thread(subprocess.run, ...)")

    def test_detector_sees_the_pattern_it_forbids(self):
        tree = ast.parse(
            "import subprocess\n"
            "async def bad():\n    subprocess.run(['git'])\n"
            "async def good():\n    def inner():\n        subprocess.run(['git'])\n"
        )
        self.assertEqual(blocking_calls(tree), [3])


if __name__ == "__main__":
    unittest.main()
