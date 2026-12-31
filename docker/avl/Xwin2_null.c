/* Null X11 back-end for AVL's plot library (Xplot11), used to build AVL headless in the ISR-Forge Docker image.

   What it is: a stand-in for plotlib/xwin11/Xwin2.c of AVL 3.52 (Mark Drela and Harold Youngren, MIT; GNU GPL v2
   or later; the plot library is LGPL v2 or later). It defines the same C entry points (the names Xwin2.c gives them
   with -DUNDERSCORE) and every one is a no-op, so AVL links without X11 and draws nothing. The Dockerfile compiles
   this file in place of Xwin2.c by pointing the plot library's make at it (`WSRC=`); no file of AVL's own source is
   edited, and AVL's numerics are untouched. ISR-Forge switches plotting off in every AVL session ("plop", "g").

   Written for ISR-Forge (first used in the AVL study, docs/research/2026-12-28-avl-stability-check.md). It is linked
   into a GPL program, so it may be used under the GNU GPL v2 or later, as AVL itself. */
typedef unsigned int uint;
void gwxrevflag_(int *r){ *r = 0; }
void gwxopen_(int *xs, int *ys, int *d){ *xs = 1024; *ys = 768; *d = 24; }
void gwxwinopen_(int *a, int *b, int *c, int *d){}
void gwxclear_(void){}
void gwxstatus_(uint *a, uint *b, uint *c, uint *d){ *a=0; *b=0; *c=800; *d=600; }
void gwxclose_(void){}
void gwxdestroy_(void){}
void gwxflush_(void){}
void gwxdisplaybuffer_(void){}
void gwxdrawtobuffer_(void){}
void gwxdrawtowindow_(void){}
void gwxline_(int *a, int *b, int *c, int *d){}
void gwxresize_(int *x, int *y){}
void gwxlinez_(int *ix, int *iy, int *n){}
void gwxpoly_(int *x, int *y, int *n){}
void gwxsetcolor_(int *p){}
void gwxsetbgcolor_(int *p){}
void gwxcolorname2rgb_(int *r, int *g, int *b, int *n, char *s, int l){ *r=0; *g=0; *b=0; }
void gwxallocrgbcolor_(int *r, int *g, int *b, int *ic){ *ic = 0; }
void gwxfreecolor_(int *p){}
void gwxstring_(int *x, int *y, char *s, int *n){}
void gwxdash_(int *m){}
void gwxreset_(void){}
void gwxpen_(int *p){}
void gwxcurs_(int *x, int *y, int *s){ *x=0; *y=0; *s=0; }
void gwxcursc_(int *x, int *y, int *b){ *x=0; *y=0; *b=0; }
void mskbits_(int *m, int *i, int *n){}
