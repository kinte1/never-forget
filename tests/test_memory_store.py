import importlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path


class MemoryStoreInitializationTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)

        self.saved_modules = {}
        self.missing = object()
        module_names = (
            "memory_store",
            "sentence_transformers",
            "sklearn",
            "sklearn.metrics",
            "sklearn.metrics.pairwise",
        )
        for name in module_names:
            self.saved_modules[name] = sys.modules.get(name, self.missing)

        # Register cleanup before changing sys.modules so it also runs if
        # importing the module or building the stubs fails during setup.
        self.addCleanup(self.restore_modules)

        for name in module_names:
            sys.modules.pop(name, None)

        # These stubs let this test import the storage code without loading
        # the optional machine-learning packages. The tests do not use them.
        sentence_transformers = types.ModuleType("sentence_transformers")
        sentence_transformers.SentenceTransformer = object

        sklearn = types.ModuleType("sklearn")
        sklearn.__path__ = []
        metrics = types.ModuleType("sklearn.metrics")
        metrics.__path__ = []
        pairwise = types.ModuleType("sklearn.metrics.pairwise")
        pairwise.cosine_similarity = object

        sys.modules["sentence_transformers"] = sentence_transformers
        sys.modules["sklearn"] = sklearn
        sys.modules["sklearn.metrics"] = metrics
        sys.modules["sklearn.metrics.pairwise"] = pairwise

        self.memory_store = importlib.import_module("memory_store")
        self.memory_file = Path(self.temporary_directory.name) / "data" / "memories.json"
        self.memory_store.MEMORY_FILE = str(self.memory_file)

    def restore_modules(self):
        for name, original_module in self.saved_modules.items():
            if original_module is self.missing:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original_module

    def test_missing_storage_creates_parent_file_and_empty_list(self):
        self.assertFalse(self.memory_file.parent.exists())

        memories = self.memory_store.load_memories()

        self.assertEqual(memories, [])
        self.assertIsInstance(memories, list)
        self.assertTrue(self.memory_file.parent.is_dir())
        self.assertTrue(self.memory_file.is_file())
        with self.memory_file.open(encoding="utf-8") as file:
            self.assertEqual(json.load(file), [])

    def test_missing_nested_directories_are_created(self):
        self.memory_store.MEMORY_FILE = str(
            Path(self.temporary_directory.name) / "one" / "two" / "three" / "memories.json"
        )
        nested_memory_file = Path(self.memory_store.MEMORY_FILE)

        self.assertEqual(self.memory_store.load_memories(), [])
        self.assertTrue(nested_memory_file.parent.is_dir())
        self.assertTrue(nested_memory_file.is_file())

    def test_existing_memories_are_returned_without_changing_file(self):
        self.memory_file.parent.mkdir(parents=True)
        contents = '[{"text": "remember this", "embedding": [0.1, 0.2]}]'
        self.memory_file.write_text(contents, encoding="utf-8")

        memories = self.memory_store.load_memories()

        self.assertEqual(
            memories,
            [{"text": "remember this", "embedding": [0.1, 0.2]}],
        )
        self.assertEqual(self.memory_file.read_text(encoding="utf-8"), contents)

    def test_json_values_keep_their_python_types_and_values(self):
        self.memory_file.parent.mkdir(parents=True)
        contents = '["note", 7, 2.5, true, false, null, {"text": "saved"}]'
        self.memory_file.write_text(contents, encoding="utf-8")

        result = self.memory_store.load_memories()

        self.assertEqual(
            result,
            ["note", 7, 2.5, True, False, None, {"text": "saved"}],
        )
        self.assertIsInstance(result, list)
        self.assertIsInstance(result[0], str)
        self.assertIsInstance(result[1], int)
        self.assertIsInstance(result[2], float)
        self.assertIs(result[3], True)
        self.assertIs(result[4], False)
        self.assertIsNone(result[5])
        self.assertIsInstance(result[6], dict)


if __name__ == "__main__":
    unittest.main()
