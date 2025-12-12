import time
import numpy as np

from scipy.signal import savgol_filter
from scipy import signal

from datetime import datetime
import csv


class DataMaster():
    def __init__(self):
        self.sync = "@?@\n"
        self.sync_ok = "!"
        self.StartStream = "@A@\n"
        self.StopStream = "@S@\n"
        self.SynchChannel = 0 # number of channels
        self.n_adc_channels = 4  # ADC0..ADC3

        self.msg = []
        self.msgCopy = []
        self.DataReady = False

        self.XData = []
        self.YData = []
        self.YDisplay = []
        self.XDisplay = []
  
          # Initialize variables for OD processing.
        self.prev_intensity = None  # Will store the most recent (single) intensity measurement.
        self.OD_data = []           # List to accumulate computed OD values.
        self.OD_times = []          # List to accumulate corresponding time (or x) values.
        self.grouped_rows = {}
        # --- Source–detector distances per channel (in cm) ---
        # Ch0, Ch1, Ch2, Ch3
        self.sd_dist_cm = [0.5, 1.0, 2.5, 3.0]




        self.FunctionMaster = {
            "RawData": self.RawData,
            "VoltageDisplay": self.VoltData,
            "LED1_740nm": self.LED1Raw,       
            "LED2_850nm": self.LED2Raw,       
            "DigitalFilter": self.DigitalFilter,
            
            "SavgolFilter": self.SavgolFilter,
            "RawAll": self.RawAll,                    # 1. raw intensity all (LED1, LED2, OFF)
            "LED1_740nm": self.LED1Raw,               # 2. LED1 only
            "LED2_850nm": self.LED2Raw,               # 3. LED2 only
            # "OD_740": self.OD_LED1,                   # 4. OD from LED1
            # "OD_850": self.OD_LED2,                   # 5. OD from LED2
            "delta_HbO_Hb": self.delta_HbO_Hb,
            "HbO_Hb": self.HbO_Hb,                     # 6. estimated HbO & Hb   
            "dOD_740": self.dOD_LED1,
            "dOD_850": self.dOD_LED2       
            
        }

        self.DisplayTimeRange = .0002 # how long you want to see the data in s

        self.ChannelNum = {
            'Ch0': 0,
            'Ch1': 1,
            'Ch2': 2,
            'Ch3': 3,
   
            
        }
        self.ChannelColor = {
            'Ch0': 'blue',
            'Ch1': 'green',
            'Ch2': 'red',
            'Ch3': 'cyan',
      
        }
            # --- Store per-wavelength data per ADC channel (0..3) ---
        self.n_adc_channels = 4  # ADC0..ADC3

        # For each ADC channel, we store time series of LED1, LED2, and OFF means:
        self.LED1Hist = [[] for _ in range(self.n_adc_channels)]  # 740 nm window
        self.LED2Hist = [[] for _ in range(self.n_adc_channels)]  # 850 nm window
        self.OFFHist  = [[] for _ in range(self.n_adc_channels)]  # dark / background

        # In each packet, we keep the current sample:
        self.current_led1 = [0.0] * self.n_adc_channels
        self.current_led2 = [0.0] * self.n_adc_channels
        self.current_off  = [0.0] * self.n_adc_channels

            # --- OD baselines (per channel, per wavelength) ---
        self.baseline_led1 = [None] * self.n_adc_channels  # baseline for LED1-OFF
        self.baseline_led2 = [None] * self.n_adc_channels  # baseline for LED2-OFF

        # --- Simple two-wavelength MBLL parameters (PLACEHOLDER values) ---
        # These are example extinction coefficients; replace with your own
        # from literature if you want correct absolute values.
        self.e_HbO_740 = 1274.7105  # Mol/L/cm
        self.e_Hb_740  = 3058.384
        self.e_HbO_850 = 2526.391
        self.e_Hb_850  = 1798.643

        # Precompute inverse of 2x2 matrix for MBLL:
        # [OD740] = [e_HbO_740  e_Hb_740] [HbO]
        # [OD850]   [e_HbO_850  e_Hb_850] [Hb ]
        det = (self.e_HbO_740 * self.e_Hb_850 -
               self.e_Hb_740  * self.e_HbO_850)
        if abs(det) < 1e-9:
            # Degenerate; just avoid crash, you'll get 0s
            self.invMBLL = None
        else:
            self.invMBLL = [
                [ self.e_Hb_850 / det, -self.e_Hb_740 / det],
                [-self.e_HbO_850 / det, self.e_HbO_740 / det]
            ]

    def FileNameFunc(self):
        now = datetime.now()
        self.filename = now.strftime("%Y%m%d%H%M%S")+".csv"

    def SaveData(self, gui):
        data = [elt for elt in self.IntMsg]
        data.insert(0, self.XData[len(self.XData)-1])
        if gui.save:
            with open(self.filename, 'a', newline='') as f:
                data_writer = csv.writer(f)
                data_writer.writerow(data)

    def DecodeMsg(self):
        """
        ESP32 sends one CSV line per cycle:

            t_ms,
            led1_ch0, led1_ch1, led1_ch2, led1_ch3,
            led2_ch0, led2_ch1, led2_ch2, led2_ch3,
            off_ch0,  off_ch1,  off_ch2,  off_ch3

        We:
          - parse all 12 values
          - update current_led1/current_led2/current_off
          - define IntMsg = 4 LED1 values for backward compatibility
        """
        try:
            raw = self.RowMsg.decode("utf8").strip()
            parts = raw.split(",")

            # Need timestamp + 12 values
            if len(parts) < 13:
                return

            # timestamp (not used for plotting)
            t_ms = parts[0]

            vals = [float(v) for v in parts[1:13]]

            # Split
            led1 = vals[0:4]    # v0..v3
            led2 = vals[4:8]    # v4..v7
            off  = vals[8:12]   # v8..v11

            self.current_led1 = led1
            self.current_led2 = led2
            self.current_off  = off

            # Old pipeline still expects 4 channels in IntMsg
            self.IntMsg = led1

        except Exception as e:
            print("[ERROR] DecodeMsg failed:", e)
            self.IntMsg = []




    def StreamDataCheck(self):
        """
        Only mark data‐ready when we really have the right number of floats:
        """
        self.StreamData = False
        if hasattr(self, "IntMsg") and len(self.IntMsg) == self.SynchChannel:
            self.StreamData = True

    def GenChannels(self):
        self.Channels = [f"Ch{ch}" for ch in range(self.SynchChannel)]
        #print(self.SynchChannel)
        
    def buildYdata(self):
        self.YData = []
        for _ in range(self.SynchChannel):
            self.YData.append([])

    def ClearData(self):
        self.RowMsg = ""
        self.msg = []
        self.YData = []
        self.XData = []
        self.DataReady = False


    def IntMsgFunc(self):
        self.IntMsg = [int(msg) for msg in self.msg] # thi swill have the int msg

    # def StreamDataCheck(self):
    #     self.StreamData = False
    #     if self.SynchChannel == len(self.msg):
    #         if self.messageLen == self.messageLenCheck:
    #             self.StreamData = True
    #             self.IntMsgFunc() 

    def SetRefTime(self):
        if len(self.XData) == 0:
            self.RefTime = time.perf_counter()
        else:
            self.RefTime = time.perf_counter() - self.XData[len(self.XData)-1]

    def UpdataXdata(self):
        if len(self.XData) == 0:
            self.XData.append(0)
        else:
            self.XData.append(time.perf_counter()-self.RefTime)

    def UpdataYdata(self):
        if not hasattr(self, "IntMsg") or not self.IntMsg:
            return

        if len(self.IntMsg) != self.n_adc_channels:
            print(f"[ERROR] IntMsg length mismatch. Expected {self.n_adc_channels}, got {len(self.IntMsg)}")
            return

        # Ensure YData has 4 lists
        if len(self.YData) != self.n_adc_channels:
            print(f"[ERROR] YData length mismatch. Expected {self.n_adc_channels}, got {len(self.YData)}")
            return

        for ch in range(self.n_adc_channels):
            # Base behaviour: LED1 stream as "raw" YData
            self.YData[ch].append(self.IntMsg[ch])

            # New histories: LED1, LED2, OFF
            self.LED1Hist[ch].append(self.current_led1[ch])
            self.LED2Hist[ch].append(self.current_led2[ch])
            self.OFFHist[ch].append(self.current_off[ch])


    def AdjustData(self):
        lenXdata = len(self.XData)
        if lenXdata == 0:
            return

        # Time window trimming
        if (self.XData[lenXdata-1] - self.XData[0]) > self.DisplayTimeRange:
            # Drop oldest X
            del self.XData[0]

            # Drop oldest from base YData
            for ydata in self.YData:
                if len(ydata) > 0:
                    del ydata[0]

            # Drop oldest from wavelength histories
            for hist_list in (self.LED1Hist, self.LED2Hist, self.OFFHist):
                for series in hist_list:
                    if len(series) > 0:
                        del series[0]

        # Rebuild display arrays from XData & YData
        x = np.array(self.XData)
        if len(x) > 0:
            # linspace for nicer spacing
            self.XDisplay = np.linspace(x.min(), x.max(), len(x), endpoint=0)
        else:
            self.XDisplay = np.array([])

        self.YDisplay = np.array(self.YData)

    def RawAll(self, gui):
        """
        Mode 1: show raw intensity for LED1, LED2, and OFF
        for the selected channel (three curves on same plot).
        """
        ch = gui.yindx
        x = self.XDisplay
        if len(x) == 0:
            return

        if ch >= self.n_adc_channels:
            return

        led1 = np.array(self.LED1Hist[ch])
        led2 = np.array(self.LED2Hist[ch])
        off  = np.array(self.OFFHist[ch])

        # Ensure same length as x (should be, because AdjustData trims them together)
        n = len(x)
        led1 = led1[-n:]
        led2 = led2[-n:]
        off  = off[-n:]

        gui.chart.plot(x, led1, label="LED1 740nm", linewidth=2)
        gui.chart.plot(x, led2, label="LED2 850nm", linewidth=2)
        gui.chart.plot(x, off,  label="OFF",        linewidth=2)
        gui.chart.legend()


 

    def RowData(self, gui):
        gui.chart.plot(gui.x, gui.y, color=gui.color,
                       dash_capstyle='projecting', linewidth=2)
    def RawData(self, gui):
        """
        Mode 1: 'rawData' — show the base raw stream for the selected channel.
        Here we simply reuse the LED1Hist data.
        """
        ch = gui.yindx               # which ADC channel (0..3) user selected
        x = self.XDisplay
        if ch >= len(self.LED1Hist):
            return
        y = np.array(self.LED1Hist[ch])
        gui.chart.plot(x, y, color=gui.color,
                       dash_capstyle='projecting', linewidth=2)

    def LED1Raw(self, gui):
        """
        Mode 2: show raw LED1 (740 nm) intensity for selected channel.
        """
        ch = gui.yindx
        x = self.XDisplay
        if len(x) == 0 or ch >= self.n_adc_channels:
            return

        y = np.array(self.LED1Hist[ch])
        n = len(x)
        y = y[-n:]

        gui.chart.plot(x, y, color=gui.color, linewidth=2)

    def LED2Raw(self, gui):
        """
        Mode 3: show raw LED2 (850 nm) intensity for selected channel.
        """
        ch = gui.yindx
        x = self.XDisplay
        if len(x) == 0 or ch >= self.n_adc_channels:
            return

        y = np.array(self.LED2Hist[ch])
        n = len(x)
        y = y[-n:]

        gui.chart.plot(x, y, color=gui.color, linewidth=2)
    
    
    def _compute_OD_series(self, ch, which_led="LED1"):
        """
        Compute OD(t) = -log( (I_led(t) - I_off(t)) / baseline )
        for the selected channel and wavelength.
        Returns (x, od_array) or (None, None) on failure.
        """
        x = self.XDisplay
        if len(x) == 0 or ch >= self.n_adc_channels:
            return None, None

        led_hist = self.LED1Hist if which_led == "LED1" else self.LED2Hist
        baseline_array = self.baseline_led1 if which_led == "LED1" else self.baseline_led2

        led = np.array(led_hist[ch])
        off = np.array(self.OFFHist[ch])

        n = min(len(x), len(led), len(off))
        if n == 0:
            return None, None

        x = x[-n:]
        led = led[-n:]
        off = off[-n:]

        signal = led - off

        # Initialize baseline if needed
        if baseline_array[ch] is None:
            # Use average of first up-to-50 positive samples as baseline
            valid = signal > 0
            if not np.any(valid):
                return None, None
            sig_valid = signal[valid]
            if sig_valid.size > 50:
                sig_valid = sig_valid[:50]
            baseline_array[ch] = np.mean(sig_valid)

        baseline = baseline_array[ch]
        if baseline <= 0:
            return None, None

        # Avoid log of <=0
        ratio = signal / baseline
        ratio[ratio <= 1e-6] = 1e-6

        od = -np.log10(ratio)  # natural log; proportional to OD

        return x, od
    

    def _compute_delta_OD_series(self, ch, which_led="LED1"):
        """
        Compute delta OD using:
            ΔOD(t) = log( V_corr(t) / V_corr(t-1) )

        where:
            V_corr = V_LED - V_OFF

        Returns (x, delta_od_array)
        """
        x = self.XDisplay
        if len(x) < 2 or ch >= self.n_adc_channels:
            return None, None

        # Select wavelength history
        led_hist = self.LED1Hist if which_led == "LED1" else self.LED2Hist

        led = np.array(led_hist[ch])
        off = np.array(self.OFFHist[ch])

        # Align lengths
        n = min(len(x), len(led), len(off))
        if n < 2:
            return None, None

        x = x[-n:]
        led = led[-n:]
        off = off[-n:]

        # --- Baseline correction (dark subtraction) ---
        Vcorr = led - off

        # Avoid invalid values
        eps = 1e-9
        Vcorr[Vcorr <= eps] = eps

        # --- ΔOD = log(V(t) / V(t-1)) ---
        delta_od = np.log10(Vcorr[1:] / Vcorr[:-1])

        # Time vector shrinks by 1
        x_out = x[1:]

        return x_out, delta_od
    

    # def OD_LED1(self, gui):
    #     """
    #     Mode 4: OD from LED1 (740 nm), using OFF subtraction & baseline.
    #     """
    #     ch = gui.yindx
    #     x, od = self._compute_OD_series(ch, which_led="LED1")
    #     if x is None:
    #         return
    #     gui.chart.plot(x, od, color=gui.color, linewidth=2)

    # def OD_LED2(self, gui):
    #     """
    #     Mode 5: OD from LED2 (850 nm), using OFF subtraction & baseline.
    #     """
    #     ch = gui.yindx
    #     x, od = self._compute_OD_series(ch, which_led="LED2")
    #     if x is None:
    #         return
    #     gui.chart.plot(x, od, color=gui.color, linewidth=2)
    def dOD_LED1(self, gui):
        """
        ΔOD for 740 nm using log(V(t)/V(t-1))
        """
        ch = gui.yindx
        x, dOD = self._compute_delta_OD_series(ch, which_led="LED1")
        if x is None:
            return

        gui.chart.plot(x, dOD, color="purple", linewidth=2, label="ΔOD 740")
        gui.chart.legend()

    def dOD_LED2(self, gui):
        """
        ΔOD for 850 nm using log(V(t)/V(t-1))
        """
        ch = gui.yindx
        x, dOD = self._compute_delta_OD_series(ch, which_led="LED2")
        if x is None:
            return

        gui.chart.plot(x, dOD, color="green", linewidth=2, label="ΔOD 850")
        gui.chart.legend()


    def HbO_Hb(self, gui):
        """
        Estimate HbO and Hb for the selected channel using OD at 740 & 850 nm,
        source–detector distance, and optional smoothing from the GUI.

        Uses:
          - self.sd_dist_cm[ch]           : distance per channel
          - self.invMBLL                  : 2x2 inverse matrix
          - gui.chartMaster.SmoothVar[][] : smoothing on/off
          - gui.chartMaster.SmoothWinVar[][] : window size
        """
        if self.invMBLL is None:
            print("[HbO_Hb] MBLL matrix not invertible.")
            return

        ch = gui.yindx
        if ch >= self.n_adc_channels:
            return

        # --- Get OD for LED1 (740) and LED2 (850) ---
        x740, od740 = self._compute_OD_series(ch, which_led="LED1")
        x850, od850 = self._compute_OD_series(ch, which_led="LED2")

        if x740 is None or x850 is None:
            return

        # Align lengths
        n = min(len(x740), len(x850), len(od740), len(od850))
        if n == 0:
            return

        x = x740[-n:]
        od740 = od740[-n:]
        od850 = od850[-n:]

        # --- Normalize by source–detector distance ---
        L_cm = self.sd_dist_cm[ch] if ch < len(self.sd_dist_cm) else 1.0
        if L_cm <= 0:
            L_cm = 1.0

        od740_norm = od740 / L_cm
        od850_norm = od850 / L_cm

        # --- MBLL inversion: [HbO, Hb]^T = invMBLL * [OD740_norm, OD850_norm]^T ---
        inv = self.invMBLL

        # vectorized computation
        HbO = inv[0][0] * od740_norm + inv[0][1] * od850_norm
        Hb  = inv[1][0] * od740_norm + inv[1][1] * od850_norm

        # --- Read smoothing controls from the GUI for THIS plot row ---
        # currentMasterIndex / currentRowIndex are set in ConnGUI.UpdateChart()
        cm = gui.currentMasterIndex
        cr = gui.currentRowIndex

        try:
            doSmooth = bool(gui.chartMaster.SmoothVar[cm][cr].get())
            win      = gui.chartMaster.SmoothWinVar[cm][cr].get()
        except Exception as e:
            # Fallback: no smoothing if anything goes wrong
            print("[HbO_Hb] Smoothing control read error:", e)
            doSmooth = False
            win = 1

        # --- Decide what to plot (with or without smoothing) ---
        if doSmooth:
            HbO_plot = self._moving_average(HbO, window=win)
            Hb_plot  = self._moving_average(Hb,  window=win)
        else:
            HbO_plot = HbO
            Hb_plot  = Hb

        # --- Plot ---
        gui.chart.plot(x, HbO_plot, label="HbO", color="red",  linewidth=2, alpha=0.9)
        gui.chart.plot(x, Hb_plot,  label="Hb",  color="blue", linewidth=2, alpha=0.9)

        gui.chart.legend()

    def delta_HbO_Hb(self, gui):
        """
        Estimate HbO and Hb changes (ΔHbO, ΔHb) using ΔOD at 740 & 850 nm:

            ΔOD(t) = log( Vcorr(t) / Vcorr(t-1) )
            Vcorr = V_LED - V_OFF

        Includes:
        - source–detector distance normalization
        - optional moving-average smoothing from GUI
        """
        if self.invMBLL is None:
            print("[HbO_Hb] MBLL matrix not invertible.")
            return

        ch = gui.yindx
        if ch >= self.n_adc_channels:
            return

        # --- Get ΔOD for LED1 (740) and LED2 (850) ---
        x740, dOD740 = self._compute_delta_OD_series(ch, which_led="LED1")  # 740
        x850, dOD850 = self._compute_delta_OD_series(ch, which_led="LED2")  # 850

        if x740 is None or x850 is None:
            return

        # Align lengths (should already match; but keep safe)
        n = min(len(x740), len(x850), len(dOD740), len(dOD850))
        if n == 0:
            return

        x = x740[-n:]
        dOD740 = dOD740[-n:]
        dOD850 = dOD850[-n:]

        # --- Normalize by source–detector distance ---
        L_cm = self.sd_dist_cm[ch] if ch < len(self.sd_dist_cm) else 1.0
        if L_cm <= 0:
            L_cm = 1.0

        dOD740_norm = dOD740 / L_cm
        dOD850_norm = dOD850 / L_cm

        # --- MBLL inversion: [ΔHbO, ΔHb]^T = invMBLL * [ΔOD740_norm, ΔOD850_norm]^T ---
        inv = self.invMBLL

        # vectorized computation
        dHbO = inv[0][0] * dOD740_norm + inv[0][1] * dOD850_norm
        dHb  = inv[1][0] * dOD740_norm + inv[1][1] * dOD850_norm

        # --- Read smoothing controls from the GUI for THIS plot row ---
        cm = gui.currentMasterIndex
        cr = gui.currentRowIndex

        try:
            doSmooth = bool(gui.chartMaster.SmoothVar[cm][cr].get())
            win = gui.chartMaster.SmoothWinVar[cm][cr].get()
        except Exception as e:
            print("[HbO_Hb] Smoothing control read error:", e)
            doSmooth = False
            win = 1

        # --- Decide what to plot (with or without smoothing) ---
        if doSmooth:
            dHbO_plot = self._moving_average(dHbO, window=win)
            dHb_plot  = self._moving_average(dHb,  window=win)
        else:
            dHbO_plot = dHbO
            dHb_plot  = dHb

        # --- Plot ---
        gui.chart.plot(x, dHbO_plot, label="ΔHbO", color="red",  linewidth=2, alpha=0.9)
        gui.chart.plot(x, dHb_plot,  label="ΔHb",  color="blue", linewidth=2, alpha=0.9)
        gui.chart.legend()


    def _moving_average(self, arr, window=26):
        """
        Simple moving average.
        'window' may be string (from GUI), we convert it to int.
        If window is invalid or too small/large, return original array.
        """
        arr = np.asarray(arr)

        if arr.size == 0:
            return arr

        # Convert window to int safely
        try:
            w = int(window)
        except Exception:
            w = 1

        if w <= 1 or w > arr.size:
            # No smoothing if window is 1 or bigger than signal
            return arr

        kernel = np.ones(w, dtype=float) / float(w)
        return np.convolve(arr, kernel, mode="same")



    def VoltData(self, gui):
        gui.chart.plot(gui.x, (gui.y/4096)*3.3, color=gui.color,
                       dash_capstyle='projecting', linewidth=2)
        print(gui.y)
    
    
    def SavgolFilter(self, gui):
        x = gui.x
        y = gui.y
        w = savgol_filter(y, 1001, 2)
        gui.chart.plot(x, w, color="#db2775",
                       dash_capstyle='projecting', linewidth=2)

    def DigitalFilter(self, gui):
        x = gui.x
        y = gui.y
        b, a = signal.ellip(4, 0.01, 120, 0.125)
        fgust = signal.filtfilt(b, a, y, method="gust")
        gui.chart.plot(x, fgust, color="#bd1c1c",
                       dash_capstyle='projecting', linewidth=2)



