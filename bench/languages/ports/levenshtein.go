package main

import (
	"fmt"
	"os"
	"strings"
)

func distance(s, t string) int32 {
	if len(s) > len(t) {
		s, t = t, s
	}
	prev := make([]int32, len(s)+1)
	curr := make([]int32, len(s)+1)
	for j := range prev {
		prev[j] = int32(j)
	}
	for i := 1; i <= len(t); i++ {
		curr[0] = int32(i)
		for j := 1; j <= len(s); j++ {
			cost := int32(1)
			if s[j-1] == t[i-1] {
				cost = 0
			}
			curr[j] = min(prev[j]+1, curr[j-1]+1, prev[j-1]+cost)
		}
		prev, curr = curr, prev
	}
	return prev[len(s)]
}

func distances(words []string) []int32 {
	list := make([]int32, 0, len(words)*(len(words)-1)/2)
	for i := range words {
		for j := i + 1; j < len(words); j++ {
			list = append(list, distance(words[i], words[j]))
		}
	}
	return list
}

func main() {
	number(2)
	if len(os.Args) < 4 {
		os.Exit(2)
	}
	text, err := os.ReadFile(os.Args[3])
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	words := strings.Split(strings.TrimSuffix(string(text), "\n"), "\n")
	bench(func() []int32 { return distances(words) }, func(list []int32) int {
		sum := 0
		for _, d := range list {
			sum += int(d)
		}
		return sum
	})
}
