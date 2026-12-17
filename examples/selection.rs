// Move one row in a nonempty list, stopping at either end.
// fire: requires index < count
// fire: ensures result < count
pub fn move_selection(index: u64, count: u64, down: bool) -> u64 {
    let last = count - 1;
    if down {
        return (index + 1).min(last);
    }
    if index == 0 { 0 } else { index - 1 }
}

// Check the viewport without adding its height to the first row index.
pub fn selection_visible(index: u64, first: u64, rows: u64) -> bool {
    index >= first && index - first < rows
}
