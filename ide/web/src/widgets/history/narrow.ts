// Whether the History page's scroll pane is narrow (under NARROW_AT px): each line's table then takes the narrow
// column widths (model/historyLine's widths) and its meters a shorter label and track.
import { createContext, useContext } from "react";

export const NARROW_AT = 1320;
export const Narrow = createContext(false);
export const useNarrow = () => useContext(Narrow);
