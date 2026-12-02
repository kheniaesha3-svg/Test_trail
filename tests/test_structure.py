"""Guards for the project layout: broken links and typos are caught here, without starting a server."""
import re
import unittest
from pathlib import Path

from app import config

ROOT = config.ROOT_DIR


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class LayoutTests(unittest.TestCase):
    def test_run_py_is_the_only_python_file_in_the_project_root(self):
        self.assertEqual(sorted(p.name for p in ROOT.glob("*.py")), ["run.py"])

    def test_every_folder_of_code_is_a_package(self):
        for folder in (ROOT / "app", ROOT / "app" / "routes", ROOT / "app" / "services", ROOT / "tests"):
            self.assertTrue((folder / "__init__.py").is_file(), folder)

    def test_the_documents_a_newcomer_looks_for_exist(self):
        for name in ("README.md", "requirements.txt", ".env", ".gitignore"):
            self.assertTrue((ROOT / name).is_file(), name)


class TemplateLinkTests(unittest.TestCase):
    def test_every_css_and_js_file_a_page_loads_exists(self):
        pages = list(config.TEMPLATES_DIR.glob("*.html"))
        self.assertTrue(pages)
        for page in pages:
            for url in re.findall(r'(?:href|src)="(/static/[^"?]+)', read(page)):
                self.assertTrue((config.APP_DIR / url.lstrip("/")).is_file(), f"{page.name} loads missing {url}")

    def test_pages_use_the_automatic_version_number_for_cache_busting(self):
        for page in config.TEMPLATES_DIR.glob("*.html"):
            for tag in re.findall(r'(?:href|src)="/static/[^"]+"', read(page)):
                self.assertIn("?v={{ v }}", tag, f"{page.name}: {tag}")


class SearchPageScriptTests(unittest.TestCase):
    """The search-page scripts share one scope, so they must all be loaded, in a safe order."""
    SEARCH_ORDER = ["common", "state", "card-details", "reviews", "filters", "review-panel", "compare",
                    "cards", "location", "search", "occasion", "sidebar", "restore"]

    def test_scripts_are_loaded_in_the_documented_order_with_restore_last(self):
        loaded = re.findall(r'src="/static/js/([\w-]+)\.js', read(config.TEMPLATES_DIR / "index.html"))
        self.assertEqual(loaded, self.SEARCH_ORDER)

    def test_no_script_file_is_forgotten(self):
        on_disk = {p.stem for p in (config.STATIC_DIR / "js").glob("*.js")}
        self.assertEqual(on_disk, set(self.SEARCH_ORDER) | {"restaurant"})

    def test_the_restaurant_page_loads_its_own_script(self):
        loaded = re.findall(r'src="/static/js/([\w-]+)\.js', read(config.TEMPLATES_DIR / "restaurant.html"))
        self.assertEqual(loaded, ["common", "restaurant"])


class SettingsDocumentedTests(unittest.TestCase):
    def test_every_setting_in_env_is_really_read_by_the_code(self):
        names = set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]{3,})=", read(ROOT / ".env"), re.M))
        self.assertGreaterEqual(len(names), 8)
        code = "\n".join(read(p) for p in (ROOT / "app").rglob("*.py")) + read(ROOT / "run.py")
        for name in sorted(names):
            self.assertIn(f'"{name}"', code, f"{name} is in .env but no code reads it")


if __name__ == "__main__":
    unittest.main()
