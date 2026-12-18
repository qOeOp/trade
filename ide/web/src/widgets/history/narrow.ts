// The History page's scroll pane as each line's table lays out on it: whether it is narrow (under NARROW_AT px: the
// narrow column widths of model/historyLine's widths, the line list without its line of returns) and the width a line's table
// fills (its segment tiles share what the fixed columns leave).
import { createContext, useContext } from "react";

export const NARROW_AT = 1320;
export const Pane = createContext({ narrow: false, width: 0 });
export const useNarrow = () => useContext(Pane).narrow;
export const usePaneWidth = () => useContext(Pane).width;
