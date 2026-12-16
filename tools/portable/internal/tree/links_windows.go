package tree

import (
	"os"
	"syscall"
)

const pinnedReadDir = true

func typeStream(f *os.File) *os.File { return f }

// Junctions and other reparse points aren't always reported as symlinks.
func isLink(info os.FileInfo) bool {
	attrs := info.Sys().(*syscall.Win32FileAttributeData)
	return attrs.FileAttributes&syscall.FILE_ATTRIBUTE_REPARSE_POINT != 0
}

// Windows FileInfo doesn't expose a hard-link count. Query the actual handle
// for workspace scans only; ordinary fdu counts every directory entry.
func singleLink(dir *os.Root, name string, info os.FileInfo) (bool, error) {
	f, err := dir.Open(name)
	if err != nil {
		return false, err
	}
	defer f.Close()
	opened, err := f.Stat()
	if err != nil || !os.SameFile(info, opened) {
		return false, err
	}
	var attrs syscall.ByHandleFileInformation
	err = syscall.GetFileInformationByHandle(syscall.Handle(f.Fd()), &attrs)
	return attrs.NumberOfLinks == 1, err
}
