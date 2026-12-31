import sys

import commands

REGISTRY = {"version": commands.version}


def main(argv):
    return REGISTRY[argv[0]]()


if __name__ == "__main__":
    print(main(sys.argv[1:]))
