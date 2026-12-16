package main

import (
	"bufio"
	"strings"

	"fire/tools/internal/cli"
	"fire/tools/internal/tree"
)

func main() { cli.Run("ffd", run) }

func run(args []string, out *bufio.Writer) error {
	workspace := len(args) == 3 && args[0] == "--workspace"
	if workspace {
		args = args[1:]
	}
	pattern, dir := "", "."
	switch len(args) {
	case 2:
		pattern, dir = args[0], args[1]
	case 1:
		pattern = args[0]
	case 0:
	default:
		return cli.Usage("usage: ffd [NAME_SUBSTRING] [DIR]")
	}
	tty := cli.Terminal()
	return tree.Find(dir, workspace, func(prefix, name string) error {
		if !strings.Contains(name, pattern) {
			return nil
		}
		if tty {
			prefix = cli.Clean(prefix)
			name = cli.Clean(name)
		}
		out.WriteString(prefix)
		out.WriteString(name)
		return out.WriteByte('\n')
	})
}
