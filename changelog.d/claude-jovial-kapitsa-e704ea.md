- The Market page's news no longer loses a whole RSS feed to one numeric character reference past U+10FFFF
  (such as `&#99999999;`): it reads as U+FFFD and the feed's other headlines stay (#4199).
