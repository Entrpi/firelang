// Package tree implements the regular-file walk shared by ffd and fdu.
package tree

import (
	"errors"
	"fmt"
	"io"
	"math"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
)

// Find visits regular files in directory order, without fetching sizes.
func Find(path string, workspace bool, visit func(prefix, name string) error) error {
	w := walker{workspace: workspace, visit: visit}
	return w.start(path)
}

// Size sums logical bytes, counting each regular file entry.
func Size(path string, workspace bool) (uint64, error) {
	w := walker{workspace: workspace}
	err := w.start(path)
	return w.total, err
}

func (w *walker) start(path string) error {
	var root *os.Root
	var err error
	if w.workspace {
		root, err = workspaceRoot(path)
	} else {
		// Strip trailing separators and /. so Lstat checks the root itself.
		// Don't clean internal '..' across a possible symlink in a trusted path.
		path = filepath.FromSlash(path)
		for len(path) > len(filepath.VolumeName(path))+1 {
			last := len(path) - 1
			if !os.IsPathSeparator(path[last]) && !(path[last] == '.' && os.IsPathSeparator(path[last-1])) {
				break
			}
			path = path[:last]
		}
		info, e := os.Lstat(path)
		if e != nil {
			return e
		}
		root, err = openDir(nil, path, info)
	}
	if err != nil {
		return err
	}
	defer root.Close()
	if w.workspace && path == "." {
		path = ""
	}
	return w.walk(root, filepath.FromSlash(path), 0)
}

func allowed(name string) bool {
	if name == "" || name[0] == '.' {
		return false
	}
	for i := range name {
		if name[i] < 32 || name[i] >= 127 {
			return false
		}
	}
	if runtime.GOOS == "windows" {
		if !filepath.IsLocal(name) || strings.TrimRight(name, ". ") != name {
			return false
		}
		name = strings.ToLower(name)
	}
	switch name {
	case "node_modules", "vendor", "dist", "build":
		return false
	}
	return true
}

func workspaceRoot(path string) (*os.Root, error) {
	if len(path) >= 1024 {
		return nil, errors.New("workspace path too long")
	}
	dir, err := os.OpenRoot(".")
	if err != nil || path == "." {
		return dir, err
	}
	for _, part := range strings.Split(filepath.ToSlash(path), "/") {
		if !allowed(part) {
			dir.Close()
			return nil, errors.New("expected a relative, visible workspace directory")
		}
		info, err := dir.Lstat(part)
		if err != nil {
			dir.Close()
			return nil, err
		}
		next, err := openDir(dir, part, info)
		dir.Close()
		if err != nil {
			return nil, err
		}
		dir = next
	}
	return dir, nil
}

// Keep the parent pinned, and check that the directory we opened is the
// same one we inspected without following links. Root also confines lookups
// to the current directory in case a name is swapped out mid-walk.
func openDir(parent *os.Root, name string, info os.FileInfo) (*os.Root, error) {
	if !info.IsDir() || isLink(info) {
		return nil, fmt.Errorf("%s: expected a non-link directory", name)
	}
	var child *os.Root
	var err error
	if parent == nil {
		child, err = os.OpenRoot(name)
	} else {
		child, err = parent.OpenRoot(name)
	}
	if err != nil {
		return nil, err
	}
	opened, err := child.Stat(".")
	if err != nil || !os.SameFile(info, opened) {
		child.Close()
		return nil, fmt.Errorf("%s: cannot verify directory", name)
	}
	return child, nil
}

type walker struct {
	workspace bool
	seen      int
	visit     func(prefix, name string) error
	total     uint64
}

func (w *walker) walk(dir *os.Root, prefix string, depth int) error {
	if depth > 64 {
		return fmt.Errorf("%s: directory depth exceeds 64", prefix)
	}
	if prefix != "" && !os.IsPathSeparator(prefix[len(prefix)-1]) {
		prefix += string(os.PathSeparator)
	}
	f, err := dir.Open(".")
	if err != nil {
		return err
	}
	if !w.workspace && w.visit != nil && pinnedReadDir {
		f = typeStream(f)
		defer f.Close()
		return w.find(f, dir, prefix, depth)
	}
	defer f.Close()
	for {
		names, err := f.Readdirnames(128)
		if e := w.batch(dir, prefix, names, depth); e != nil {
			return e
		}
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return err
		}
	}
}

func (w *walker) find(f *os.File, dir *os.Root, prefix string, depth int) error {
	for {
		entries, err := f.ReadDir(128)
		for _, e := range entries {
			if runtime.GOOS == "windows" {
				// Cached listing attributes catch non-symlink reparse points.
				info, err := e.Info()
				if err != nil {
					return err
				}
				if isLink(info) {
					continue
				}
			}
			if e.IsDir() {
				// Recheck and pin all directories, even with a known type.
				if err := w.entry(dir, prefix, e.Name(), depth); err != nil {
					return err
				}
			} else if e.Type().IsRegular() {
				if err := w.visit(prefix, e.Name()); err != nil {
					return err
				}
			}
		}
		if err == io.EOF {
			return nil
		}
		if err != nil {
			return err
		}
	}
}

func (w *walker) batch(dir *os.Root, prefix string, names []string, depth int) error {
	if depth == 0 && w.visit == nil && !w.workspace && len(names) >= 4 {
		return w.parallel(dir, prefix, names)
	}
	for _, name := range names {
		if w.workspace {
			w.seen++
			if w.seen > 4096 {
				return errors.New("workspace exceeds 4096 entries; choose a narrower directory")
			}
			if !allowed(name) {
				continue
			}
			if len(prefix)+len(name) >= 1024 {
				return errors.New("workspace path too long")
			}
		}
		if err := w.entry(dir, prefix, name, depth); err != nil {
			return err
		}
	}
	return nil
}

func (w *walker) entry(dir *os.Root, prefix, name string, depth int) error {
	info, err := dir.Lstat(name)
	if err != nil || isLink(info) {
		return err
	}
	if info.IsDir() {
		child, err := openDir(dir, name, info)
		if err != nil {
			return err
		}
		defer child.Close()
		return w.walk(child, prefix+name, depth+1)
	}
	if !info.Mode().IsRegular() {
		return nil
	}
	if w.workspace {
		ok, err := singleLink(dir, name, info)
		if err != nil || !ok {
			return err
		}
	}
	if w.visit != nil {
		return w.visit(prefix, name)
	}
	if info.Size() < 0 {
		return fmt.Errorf("%s: byte count overflow", prefix+name)
	}
	return w.add(prefix, name, uint64(info.Size()))
}

func (w *walker) add(prefix, name string, size uint64) error {
	if size > math.MaxUint64-w.total {
		return fmt.Errorf("%s: byte count overflow", prefix+name)
	}
	w.total += size
	return nil
}

// Only unrestricted size scans fan out, and only at the top level. Keep
// the parent pinned until every lane finishes; fold results in input order.
func (w *walker) parallel(dir *os.Root, prefix string, names []string) error {
	var wg sync.WaitGroup
	errs := make([]error, len(names))
	totals := make([]uint64, len(names))
	lanes := min(4, runtime.GOMAXPROCS(0))
	for lane := range lanes {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for i := lane; i < len(names); i += lanes {
				var sub walker
				if err := sub.entry(dir, prefix, names[i], 0); err != nil {
					errs[i] = err
					return
				}
				totals[i] = sub.total
			}
		}()
	}
	wg.Wait()
	for i, size := range totals {
		if errs[i] != nil {
			return errs[i]
		}
		if err := w.add(prefix, names[i], size); err != nil {
			return err
		}
	}
	return nil
}
