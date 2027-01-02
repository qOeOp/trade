import { useState } from "react";
import { machinesDialog } from "../../state/machines";
import { usePaperPanel } from "../../state/paper";
import { resetShell } from "../../state/shell";
import { theme, THEME_LABEL, useTheme, type ThemeChoice } from "../../state/theme";
import { timeZone, useTimeZone } from "../../state/timeZone";
import { TIME_ZONES, TIME_ZONE_LABEL } from "../../lib/time";
import { Icon } from "../../icons/Icon";
import { AboutDialog } from "../../widgets/About";
import { Dropdown, DropdownItem, DropdownLabel, DropdownRadio, DropdownSeparator } from "../../ui/Dropdown";

const THEMES = (Object.keys(THEME_LABEL) as ThemeChoice[]).map((value) => ({ value, label: THEME_LABEL[value] }));
const ZONES = TIME_ZONES.map((value) => ({ value, label: TIME_ZONE_LABEL[value] }));

/** The page's settings: theme, time zone, layout, and what this deployment runs. */
export function SettingsMenu() {
  const choice = useTheme(), zone = useTimeZone(), paper = usePaperPanel();
  const [about, setAbout] = useState(false);
  return (
    <>
      <Dropdown label="Settings" align="end" variant="icon" trigger={<span className="text-icon"><Icon name="settings" size={20} /></span>}>
        <DropdownLabel>Theme</DropdownLabel>
        <DropdownRadio value={choice} options={THEMES} onChange={(v) => theme.set(v)} />
        <DropdownSeparator />
        <DropdownLabel>Time zone</DropdownLabel>
        <DropdownRadio value={zone} options={ZONES} onChange={(value) => timeZone.set(value)} />
        <DropdownSeparator />
        <DropdownItem onSelect={resetShell}>Reset tool window layout</DropdownItem>
        {paper && <DropdownItem onSelect={() => machinesDialog.set({ page: "list" })}>Remote machines…</DropdownItem>}
        <DropdownItem onSelect={() => setAbout(true)}>About this deployment</DropdownItem>
      </Dropdown>
      <AboutDialog open={about} onClose={() => setAbout(false)} />
    </>
  );
}
