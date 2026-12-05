- First start's Copy button for the DoltHub key copies through the IDE's clipboard helper, so on a page served off a
  secure origin (a LAN `http://` address) it copies by the fallback instead of throwing, and says Copied only once the
  key was copied (#4200).
