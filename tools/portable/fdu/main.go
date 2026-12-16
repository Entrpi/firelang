package main

import (
	"bufio"
	"fmt"

	"fire/tools/internal/cli"
	"fire/tools/internal/tree"
)

func main() { cli.Run("fdu", run) }

func run(args []string, out *bufio.Writer) error {
	workspace := len(args) == 2 && args[0] == "--workspace"
	if !workspace && len(args) > 1 {
		return cli.Usage("usage: fdu [DIR]")
	}
	dir := "."
	if len(args) > 0 {
		dir = args[len(args)-1]
	}
	total, err := tree.Size(dir, workspace)
	if err != nil {
		return err
	}
	if cli.Terminal() {
		dir = cli.Clean(dir)
	}
	_, err = fmt.Fprintln(out, total, dir)
	return err
}
