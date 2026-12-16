//go:build unix

package tree

import (
	"go/version"
	"os"
	"runtime"
	"syscall"
)

func isLink(info os.FileInfo) bool { return info.Mode()&os.ModeSymlink != 0 }

func singleLink(_ *os.Root, _ string, info os.FileInfo) (bool, error) {
	return info.Sys().(*syscall.Stat_t).Nlink == 1, nil
}

// Older Go releases can resolve DT_UNKNOWN via a path-based Lstat. Only
// use ReadDir where its fallback is relative to the open directory handle.
var pinnedReadDir = version.Compare(runtime.Version(), "go1.26.3") >= 0

// ReadDir on a file opened through os.Root eagerly stats even known types
// so that a later DirEntry.Info is safe. We only use Type and Name; use a
// duplicate of the same pinned descriptor to keep the d_type fast path.
func typeStream(f *os.File) *os.File {
	fd, err := syscall.Dup(int(f.Fd()))
	if err != nil {
		return f
	}
	syscall.CloseOnExec(fd)
	f.Close()
	return os.NewFile(uintptr(fd), f.Name())
}
