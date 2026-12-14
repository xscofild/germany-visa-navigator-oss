"""Read one untrusted document in a disposable process."""

import json
import sys
from dataclasses import asdict


def main():
    if sys.platform == 'linux':
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        resource.setrlimit(resource.RLIMIT_AS, (800 * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (150, 155))

    from .documents import DocumentError, MAX_FILE_BYTES, read_document

    try:
        data = sys.stdin.buffer.read(MAX_FILE_BYTES + 1)
        # Keep any diagnostic text from native libraries outside the JSON channel.
        channel = sys.stdout
        sys.stdout = sys.stderr
        try:
            output = {'document': asdict(read_document(data, 'input' + sys.argv[1]))}
        finally:
            sys.stdout = channel
    except DocumentError as error:
        output = {'error': str(error)}
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False).encode('utf-8'))


if __name__ == '__main__':
    main()
