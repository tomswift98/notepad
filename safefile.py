"""Writes files so that something going wrong, such as a full disk, never costs what was in them."""
#
# Use this file under either license, whichever you prefer:
# the GLWT Public License (see LICENSE), or the GNU General Public License
# version 3 or any later version (see LICENSE-GPL-3.0).

import errno
import logging as log
import os
import stat
import sys
import tempfile


class DamagedError(OSError):
    """The file could not be written, and could not be put back either. The message says where the old contents are."""


def write(path, data, spare_folder):
    """Replace the contents of a file, or create it. After an error, the file is what it was before.

    Links, the owner, permissions and other properties stay. The spare folder is where a safety copy
    goes if there is no room for it beside the file."""
    if os.name != 'nt':
        path = os.path.realpath(path)  # a link stays a link
    if not os.path.exists(path):
        create(path, data)
        return
    with open(path, 'r+b'):
        pass  # only checks that writing is allowed. Replacing a file does not need its permission.
    if path.startswith(('/proc/', '/sys/')) and sys.platform.startswith('linux'):
        with open(path, 'wb', buffering=0) as f:
            f.write(data)  # these are settings of the system rather than files, and take a value in one go
    elif not (may_be_replaced(path) and replace(path, data)):
        overwrite(path, data, spare_folder)


def create(path, data):
    f = open(path, 'xb')
    try:
        with f:
            write_all(f, data)
    except OSError:
        os.unlink(path)
        raise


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


def replace(path, data):
    """Write a new file and give it the name of the old one. Return False if it could not be made the same."""
    folder, name = os.path.split(path)
    try:
        # Programs that read a whole folder of settings, such as cron and sudo, skip names with these dots
        handle, new_path = tempfile.mkstemp(prefix='.%s.' % name[:100], suffix='.tmp', dir=folder)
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
        os.unlink(new_path)
        if error.errno in (errno.ENOSPC, errno.EDQUOT, errno.EFBIG, errno.EIO):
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
    attributes = {name: os.getxattr(path, name) for name in list_attributes(path)}
    for name, value in attributes.items():
        if name not in list_attributes(new) or os.getxattr(new, name) != value:
            os.setxattr(new, name, value)
    if set(list_attributes(new)) != set(attributes) or os.fstat(new).st_mode != info.st_mode:
        raise OSError(errno.EPERM, 'the properties of the file cannot be copied')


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
        os.unlink(copy)
        raise
    os.unlink(copy)


def safety_copy(path, data, spare_folder):
    """Return the path of a copy that only this user can read. Raise OSError if there is no room for one."""
    folder, name = os.path.split(path)
    for place in (folder, spare_folder):
        copy = None
        try:
            os.makedirs(place, exist_ok=True)
            handle, copy = tempfile.mkstemp(prefix='.%s.' % name[:100], suffix='.tmp', dir=place)
            with open(handle, 'wb') as f:
                write_all(f, data)
            return copy
        except OSError as error:
            if copy:
                os.unlink(copy)
            problem = error
    raise problem


def write_into(path, data):
    # Opening it with 'wb' would empty it first
    with open(path, 'r+b') as f:
        f.write(data)
        f.truncate()
        write_all(f, b'')
