import unittest

from update_source import update_recipe

PIN = '6dafebc7cc7863e40840488a6e673f918965b0a4'
RECIPE = 'name: matterbridge\nversion: "v1.26.0"\nparts:\n  matterbridge:\n    source-commit: ' + PIN + '\n'


class SourceUpdateTests(unittest.TestCase):
    def test_same_release_keeps_recipe(self):
        self.assertEqual(update_recipe(RECIPE, 'v1.26.0', PIN), (RECIPE, 'v1.26.0', False))

    def test_version_and_commit_change_together(self):
        text, old, changed = update_recipe(RECIPE, 'v1.27.0', 'a' * 40)
        self.assertTrue(changed)
        self.assertEqual(old, 'v1.26.0')
        self.assertEqual(text, RECIPE.replace('"v1.26.0"', '"v1.27.0"').replace(PIN, 'a' * 40))

    def test_moved_existing_tag_rejected(self):
        with self.assertRaises(ValueError):
            update_recipe(RECIPE, 'v1.26.0', 'a' * 40)

    def test_downgrade_rejected(self):
        with self.assertRaises(ValueError):
            update_recipe(RECIPE, 'v1.25.0', 'a' * 40)

    def test_invalid_remote_values_rejected(self):
        for tag, commit in [('v1.27.0\ninjected=true', PIN), ('../../main', PIN),
                            ('v1.27.0-rc1', PIN), ('v1.27.0', 'a' * 39 + '\n')]:
            with self.subTest(tag=tag, commit=commit), self.assertRaises(ValueError):
                update_recipe(RECIPE, tag, commit)

    def test_ambiguous_recipe_rejected(self):
        with self.assertRaises(ValueError):
            update_recipe(RECIPE + '\n    source-commit: ' + PIN + '\n', 'v1.27.0', 'a' * 40)


if __name__ == '__main__':
    unittest.main()
