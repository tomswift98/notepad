"""Checks that the lists of files in packaging/ are complete. They are kept by hand."""
import os
import re
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(*path):
    with open(os.path.join(REPO, *path), encoding='utf-8') as f:
        return f.read()


class PackagingTest(unittest.TestCase):
    def setUp(self):
        self.modules = [name for name in os.listdir(REPO) if name.endswith('.py')]
        self.images = [name for name in os.listdir(os.path.join(REPO, 'images')) if name != 'screenshot.png']
        self.deb = read('packaging', 'build_deb.sh')
        self.spec = read('packaging', 'notepad.spec')

    def test_the_deb_has_every_file(self):
        installed = re.search(r'usr/share/\$name" (notepad\.py.*?[^\\])\n', self.deb, re.DOTALL).group(1)
        self.assertEqual(sorted(installed.replace('\\', '').split()), sorted(self.modules))
        for name in self.images:
            if name.endswith('.png'):  # the others are for Windows
                self.assertIn(' images/' + name, self.deb.split('hicolor')[0])

    def test_the_programs_have_every_image(self):
        for name in self.images:
            self.assertIn("'%s'" % name, self.spec)

    def test_the_packages_know_their_version(self):
        self.assertIn('/VERSION"', self.deb)
        self.assertIn("'VERSION'), '.')", self.spec)

    def test_the_downloads_have_every_license(self):
        licenses = [name for folder in ('', 'packaging') for name in os.listdir(os.path.join(REPO, folder))
                    if name.startswith('LICENSE')]
        self.assertIn('LICENSE-libraries', licenses)
        workflow = read('.github', 'workflows', 'packages.yml')
        linux = re.search(r'tar -czf.*?(?=\n +- )', workflow, re.DOTALL).group()
        windows = re.search(r'7z a.*?(?=\n +- )', workflow, re.DOTALL).group()
        for name in licenses:
            self.assertIn("'%s'" % name, self.spec)
            for command in (linux, windows):
                self.assertIn(name, command.split())


if __name__ == '__main__':
    unittest.main()
