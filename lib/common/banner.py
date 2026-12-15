# !/usr/bin/env python3
# -*- encoding: utf-8 -*-

import random
from lib.common import about
from lib.common.utils import Utils
from lib.common.cmdline import CommandLines


Version = 'Packer Fuzzer v' + about.VERSION
red = '\033[25;31m'
green = '\033[25;32m'
yellow = '\033[25;33m'
blue = '\033[25;34m'
Fuchsia = '\033[25;35m'
cyan = '\033[25;36m'
end = '\033[0m'
colors = [red,green,yellow,blue,Fuchsia,cyan]

Banner1 = r"""{}
 _______________
< Packer Fuzzer >
 ---------------
        \   ^__^
         \  (oo)\_______
            (__)\       )\/\\
                ||----w |
                ||     ||
           {}
{}
""".format(random.choice(colors),Version,end)

Banner2 = r"""{}
 _______________
< Packer Fuzzer >
 ---------------
   \\
    \\
        .--.
       |o_o |
       |:_/ |
      //   \ \\
     (|     | )
    /'\_   _/`\\
    \___)=(___/
       {}
 {}
""".format(random.choice(colors),Version,end)

Banner3 = r'''{}
 _______________
< Packer Fuzzer >
 ---------------
    \\
     \\
                                   .::!!!!!!!:.
  .!!!!!:.                        .:!!!!!!!!!!!!
  ~~~~!!!!!!.                 .:!!!!!!!!!UWWW$$$
      :$$NWX!!:           .:!!!!!!XUWW$$$$$$$$$P
      $$$$$##WX!:      .<!!!!UW$$$$"  $$$$$$$$#
      $$$$$  $$$UX   :!!UW$$$$$$$$$   4$$$$$*
      ^$$$B  $$$$\     $$$$$$$$$$$$   d$$R"
        "*$bd$$$$      '*$$$$$$$$$$$o+#"
             """"          """""""
             {}
{}
'''.format(Fuchsia,Version,end)

Banner7 = r"""{}
 ____            _               _____
|  _ \ __ _  ___| | _____ _ __  |  ___|   _ ___________ _ __
| |_) / _` |/ __| |/ / _ \ '__| | |_ | | | |_  /_  / _ \ '__|
|  __/ (_| | (__|   <  __/ |    |  _|| |_| |/ / / /  __/ |
|_|   \__,_|\___|_|\_\___|_|    |_|   \__,_/___/___\___|_|
                                {}
{}
""".format(green,Version,end)

def RandomBanner():
    # BannerList = [Banner1,Banner2,Banner3,Banner7]
    # (importing this module used to print the banner as a side effect; now the caller decides)
    if CommandLines().cmd().silent is None:
        print(Banner7)
        print("©%s %s" % (about.COPYRIGHT_YEAR, about.TEAM_MEMBERS))
        print("Project Hub: " + about.PROJECT_URL)
        print(Utils().getMyWord("{xhlj}") + "\n")
