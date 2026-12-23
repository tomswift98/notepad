"""Writes files so that something going wrong, such as a full disk, never costs what was in them."""
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import errno
import glob
import hashlib
import logging as log
import os
import re
import stat
import struct
import sys
import tempfile

try:
    import fcntl
except ImportError:
    fcntl = None  # Windows

COPY = '.old.tmp'  # how the name of a safety copy ends


class DamagedError(OSError):
    """The file could not be written, and could not be put back either. The message says where the old contents are."""


def write(path, data, spare_folder):
    """Replace the contents of a file, or create it. After an error, the file is what it was before.

    Links, the owner, permissions and other properties stay. The spare folder is where a safety copy
    goes if there is no room for it beside the file."""
    path = follow_links(path)  # a link stays a link
    if not os.path.exists(path):
        create(path, data)
        return
    check_kind(path)
    with open(path, 'r+b'):
        pass  # only checks that writing is allowed. Replacing a file does not need its permission.
    if path.startswith(('/proc/', '/sys/')) and sys.platform.startswith('linux'):
        with open(path, 'wb', buffering=0) as f:
            # These are settings of the system rather than files, and take a value in one go
            if f.write(data) != len(data):
                raise OSError(errno.EIO, 'The system took only the first part of it')
    elif not (may_be_replaced(path) and replace(path, data)):
        overwrite(path, data, spare_folder)


def follow_links(path):
    """Return where a link leads, also if there is nothing there yet. Windows sees to that itself."""
    return path if os.name == 'nt' else os.path.realpath(path)


# These messages of the Linux kernel look like files, but reading them waits for the next one, forever
ENDLESS = re.compile('/proc/kmsg|/sys/kernel/(debug/)?tracing/.*trace_pipe(_raw)?')


def check_kind(path):
    """Raise OSError for a pipe or a device. Reading one can wait forever, and writing to one can do anything."""
    kind = os.stat(path).st_mode
    if (not stat.S_ISREG(kind) and not stat.S_ISDIR(kind)  # the system has its own words for a folder
            or ENDLESS.fullmatch(follow_links(path))):
        raise OSError('This is not a file that can be opened or saved.')


def create(path, data):
    f = open(path, 'xb')
    try:
        with f:
            write_all(f, data)
    except OSError:
        remove(path)
        raise


def remove(path):
    """Delete a file that is not needed any more. If that fails, what was done before still counts."""
    try:
        os.unlink(path)
    except OSError as error:
        log.error('unable to delete %s: %s', path, error)


def write_all(f, data):
    f.write(data)
    f.flush()
    os.fsync(f.fileno())  # wait until it is really on the disk


def may_be_replaced(path):
    """Return whether another file can take the place of this one. Then even a power cut leaves one or the other.

    Only Linux shows all the properties to copy. A file with a second name would lose it. Files for temporary use
    are often there for a program that waits for this very file, such as crontab -e."""
    info = os.stat(path)
    temporary = [os.path.realpath(folder) + os.sep for folder in (tempfile.gettempdir(), '/tmp', '/var/tmp')]
    return (sys.platform.startswith('linux') and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not path.startswith(tuple(temporary)))


def hidden_name(name):
    """Return how the name of a temporary file starts. No more than 255 bytes fit in a whole name."""
    while len(os.fsencode(name)) > 200:
        name = name[:-1]
    return '.%s.' % name


def replace(path, data):
    """Write a new file and give it the name of the old one. Return False if it could not be made the same."""
    folder, name = os.path.split(path)
    try:
        # Programs that read a whole folder of settings, such as cron and sudo, skip names with these dots
        handle, new_path = tempfile.mkstemp(prefix=hidden_name(name), suffix='.tmp', dir=folder)
    except OSError as error:
        log.info('unable to write beside %s: %s', path, error)
        return False
    try:
        with open(handle, 'wb') as f:
            write_all(f, data)
            copy_properties(path, f.fileno())
            os.fsync(f.fileno())
        os.replace(new_path, path)
    except OSError as error:
        remove(new_path)
        full = error.errno in (errno.ENOSPC, errno.EDQUOT)
        if full and len(data) > os.path.getsize(path) or error.errno in (errno.EFBIG, errno.EIO):
            raise  # it would not fit the other way either
        log.info('unable to replace %s: %s', path, error)
        return False
    sync_folder(folder)
    return True


def copy_properties(path, new):
    """Copy the owner, permissions, access lists and security labels. Raise OSError if the result is not the same."""
    info = os.stat(path)
    created = os.fstat(new)
    if (created.st_uid, created.st_gid) != (info.st_uid, info.st_gid):
        os.fchown(new, info.st_uid, info.st_gid)
    os.fchmod(new, stat.S_IMODE(info.st_mode))
    with open(path, 'rb') as f:
        if file_flags(f.fileno()) != file_flags(new):
            raise OSError(errno.EPERM, 'the file has attributes of its own')
    attributes = {name: os.getxattr(path, name) for name in list_attributes(path)}
    for name, value in attributes.items():
        if name not in list_attributes(new) or os.getxattr(new, name) != value:
            os.setxattr(new, name, value)
    if set(list_attributes(new)) != set(attributes) or os.fstat(new).st_mode != info.st_mode:
        raise OSError(errno.EPERM, 'the properties of the file cannot be copied')


# What chattr can set on a file, from linux/fs.h: the letters acdijstuxACDST. The other flags are up to the disk.
CHOSEN_FLAGS = 0x0282c0ff
GET_FLAGS = 0x80006601 | struct.calcsize('l') << 16


def file_flags(handle):
    try:
        return struct.unpack('i', fcntl.ioctl(handle, GET_FLAGS, bytes(8))[:4])[0] & CHOSEN_FLAGS
    except OSError:
        return 0  # this kind of disk has none


def list_attributes(file):
    try:
        return os.listxattr(file)
    except OSError as error:
        if error.errno == errno.ENOTSUP:
            return []
        raise


def sync_folder(folder):
    try:
        handle = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(handle)
    except OSError:
        pass  # not every kind of disk can
    finally:
        os.close(handle)


def overwrite(path, data, spare_folder):
    """Write into the file itself, with a copy of the old contents beside it until that has worked."""
    with open(path, 'rb') as f:
        old = f.read()
    copy = safety_copy(path, old, spare_folder)
    try:
        write_into(path, data)
    except OSError as problem:
        try:
            write_into(path, old)
        except OSError:
            raise DamagedError('%s\n\nThe file is damaged. What was in it before is in:\n%s' % (problem, copy))
        remove(copy)
        raise
    remove(copy)


def copy_places(path, spare_folder):
    """Return the folders where a safety copy can be, and how its name starts there."""
    folder, name = os.path.split(path)
    # the spare folder is for files from everywhere, which can have the same name
    place = hashlib.sha256(os.fsencode(folder)).hexdigest()[:8]
    return (folder, hidden_name(name)), (spare_folder, hidden_name(name) + place + '.')


def interrupted_save(path, data, spare_folder):
    """Return the newest safety copy that is left of a file with this data, or None. There only is one if Notepad
    ended while it was saving. A copy of the same data is not needed, so it is deleted."""
    path = follow_links(path)
    found = []
    try:
        for place, prefix in copy_places(path, spare_folder):
            # the random part of the name has no dots, so a longer name that starts the same does not count
            for copy in glob.glob(os.path.join(glob.escape(place), glob.escape(prefix) + '*' + COPY)):
                random_part = os.path.basename(copy)[len(prefix):-len(COPY)]
                if '.' in random_part or os.path.islink(copy) or not os.path.isfile(copy):
                    continue
                if same_contents(copy, data):
                    remove(copy)
                else:
                    found.append((os.path.getmtime(copy), copy))
    except OSError as error:
        log.info('unable to look for copies of %s: %s', path, error)
    return max(found)[1] if found else None


def same_contents(path, data):
    try:
        with open(path, 'rb') as f:
            return f.read() == data
    except OSError:
        return False  # it belongs to another user


def safety_copy(path, data, spare_folder):
    """Return the path of a copy that only this user can read. Raise OSError if there is no room for one."""
    for place, prefix in copy_places(path, spare_folder):
        copy = None
        try:
            make_folder(place)
            handle, copy = tempfile.mkstemp(prefix=prefix, suffix='.tmp', dir=place)
            with open(handle, 'wb') as f:
                write_all(f, data)
            # Only a complete copy gets the name that interrupted_save looks for
            complete = copy[:-len('.tmp')] + COPY
            os.rename(copy, complete)
            sync_folder(place)
            return complete
        except OSError as error:
            if copy:
                remove(copy)
            problem = error
    raise problem


def make_folder(folder):
    """Make a folder, and those above it. With sudo, they belong to whoever has the folder they are in."""
    missing = []
    while not os.path.isdir(folder):
        missing.append(folder)
        above = os.path.dirname(folder)
        if above == folder:
            break
        folder = above
    for name in reversed(missing):
        os.makedirs(name, exist_ok=True)
        inherit_owner(name)


def inherit_owner(path):
    """As root, give something new to the owner of the folder it is in."""
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        above = os.stat(os.path.dirname(path))
        try:
            os.chown(path, above.st_uid, above.st_gid, follow_symlinks=False)
        except OSError as error:
            log.info('unable to change the owner of %s: %s', path, error)  # say, a disk without owners


def write_into(path, data):
    # Opening it with 'wb' would empty it first
    with open(path, 'r+b') as f:
        f.write(data)
        f.truncate()
        write_all(f, b'')
