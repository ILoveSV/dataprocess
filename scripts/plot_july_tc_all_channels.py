"""Plot all twelve channels of both July 31 STOP records."""
from pathlib import Path

from plot_early_tc_shape_pair import OUT, draw_row, plt
from shape_preprocess import FS, WINDOW, read_csv

CSV_DIR=Path("D:/Lab/results/july_pump_equal_stop")
NWIN=843
N=NWIN*WINDOW
CHANNELS=12


def main():
    OUT.mkdir(exist_ok=True)
    for tc,color in [("TC1","#147883"),("TC2","#a45327")]:
        data=read_csv(CSV_DIR/f"{tc}_20260731_STOP.csv",sample_limit=N)
        mean,rms=data.mean_mv,data.rms_mv
        assert mean.shape==(NWIN,CHANNELS)
        for first in range(0,CHANNELS,4):
            fig,axes=plt.subplots(4,6,figsize=(19,11),layout="constrained")
            for row,ch in zip(axes,range(first,first+4)):
                draw_row(row,mean[:,ch],rms[:,ch],f"{tc} CH{ch+1}",color)
                row[0].set_xlim(0,N/FS)
                row[5].set_xlim(0,N/FS)
            fig.suptitle(f"7 月 31 日水泵 · {tc} 通电停机 | CH{first+1}–CH{first+4}",fontsize=16)
            fig.supxlabel("完整 CSV 的前 84.3 s；每路 843 个 0.1 s 窗，各面板独立自动缩放，不省略极端点。",fontsize=9)
            fig.savefig(OUT/f"july_{tc.lower()}_stop_ch{first+1}_{first+4}.png",dpi=145)
            plt.close(fig)
        print(f"{tc}: verified {NWIN} windows for each of {CHANNELS} channels",flush=True)


if __name__=="__main__":
    main()
