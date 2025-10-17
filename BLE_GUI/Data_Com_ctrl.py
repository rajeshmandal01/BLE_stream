import time
import numpy as np

from scipy.signal import savgol_filter
from scipy import signal

from datetime import datetime
import csv


class DataMaster():
    def __init__(self):
        self.sync = "#?#\n"
        self.sync_ok = "!"
        self.StartStream = "#A#\n"
        self.StopStream = "#S#\n"
        self.SynchChannel = 0 # number of channels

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



        self.FunctionMaster = {
            "RowData": self.RowData,
            "VoltageDisplay": self.VoltData,
            "OD": self.OD,
            "DigitalFilter": self.DigitalFilter,
            "ColorFilter": self.ColorFilter,
            "SavgolFilter": self.SavgolFilter          
            
        }

        self.DisplayTimeRange = .002 # how long you want to see the data in s

        self.ChannelNum = {
            'Ch0': 0,
            'Ch1': 1,
            'Ch2': 2,
            'Ch3': 3,
            'Ch4': 4,
            'Ch5': 5,
            'Ch6': 6,
            'Ch7': 7,
            'Ch8': 8,
            'Ch9': 9,
            'Ch10': 10,
            'Ch11': 11,
            'Ch12': 12,
            'Ch13': 13,
            'Ch14': 14,
            'Ch15': 15,
            'Ch16': 16,
            
        }
        self.ChannelColor = {
            'Ch0': 'blue',
            'Ch1': 'green',
            'Ch2': 'red',
            'Ch3': 'cyan',
            'Ch4': 'magenta',
            'Ch5': 'yellow',
            'Ch6': 'black',
            'Ch7': 'orange',
            'Ch8': 'purple',
            'Ch9': 'brown',
            'Ch10': 'pink',
            'Ch11': 'lime',
            'Ch12': 'teal',
            'Ch13': 'navy',
            'Ch14': 'olive',
            'Ch15': 'maroon',
            'Ch16': 'gold'
        }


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
        Parse lines of the form:
          #D#<t>#<f1>#<f2>#…#<f12>#13#\n
        into self.IntMsg = [t, f1, f2, …, f12].
        """
        try:
            # 1) decode & strip whitespace / trailing '#' / newline
            raw = self.RowMsg.decode("utf8").strip().rstrip("#")

            # 2) split on '#' and drop any empty tokens
            parts = [p for p in raw.split("#") if p]
            # => e.g. ['D','81248.000000','18.050000',…,'2.710000','13']

            # 3) header must be 'D'
            if not parts or parts[0] != "D":
                return

            # 4) peel off header + trailer
            parts.pop(0)          # drop 'D'
            chan_count = int(parts.pop(-1))  # should be 13

            # 5) what remains are exactly your 13 floats
            if len(parts) != chan_count:
                # bad packet, ignore
                return

            # 6) convert to floats
            self.IntMsg = [float(x) for x in parts]

            # 7) update channel count & sanity
            self.SynchChannel    = chan_count
            # rebuild your channel lists if you like:
            self.GenChannels()
            self.buildYdata()

            # debug
            print(f"[DEBUG] Decoded {chan_count} floats:", self.IntMsg)

        except Exception as e:
            print("[ERROR] DecodeMsg failed:", e)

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

    def StreamDataCheck(self):
        self.StreamData = False
        if self.SynchChannel == len(self.msg):
            if self.messageLen == self.messageLenCheck:
                self.StreamData = True
                self.IntMsgFunc() 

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
            print("[ERROR] IntMsg is missing or empty.")
            return

        if len(self.YData) != len(self.IntMsg):
            print(f"[ERROR] YData length mismatch. Expected: {len(self.IntMsg)}, Found: {len(self.YData)}")
            return

        for ch in range(len(self.IntMsg)):
            self.YData[ch].append(self.IntMsg[ch])

    def AdjustData(self):
        lenXdata = len(self.XData)
        if (self.XData[lenXdata-1] - self.XData[0]) > self.DisplayTimeRange:
            del self.XData[0]
            for ydata in self.YData:
                del ydata[0]

        self.XDisplay = np.array(self.XData)
        self.YDisplay = np.array(self.YData)


        x = np.array(self.XData)
        self.XDisplay = np.linspace(x.min(), x.max(), len(x), endpoint=0)
        self.YDisplay = np.array(self.YData)



 

    def RowData(self, gui):
        gui.chart.plot(gui.x, gui.y, color=gui.color,
                       dash_capstyle='projecting', linewidth=1)

    def VoltData(self, gui):
        gui.chart.plot(gui.x, (gui.y/4096)*3.3, color=gui.color,
                       dash_capstyle='projecting', linewidth=1)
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

    def ColorFilter(self, gui):
        '''
        Mehtod that will display a different color based on the value
        '''
        limit = 2000
        y = gui.y
        x = gui.data.XDisplay
        chart = gui.chart
        color_master = np.array(
            ['r' if k > limit else 'g' for k in y])
        limit_array = np.array(
            [limit for k in range(len(x))])
        chart.plot(x, limit_array, c='blue')
        color_0 = color_master[0]
        start_seg = 0
        for cnt in range(len(color_master)):
            if color_0 == color_master[cnt+1]:
                color_0 = color_master[cnt+1]
            else:
                chart.plot(x[start_seg:cnt+1], y[start_seg:cnt+1], c=color_0)
                start_seg = cnt
                color_0 = color_master[cnt+1]
            if (cnt + 2) == len(color_master):
                chart.plot(x[start_seg:cnt+1], y[start_seg:cnt+1], c=color_0)
                break
        chart.set_ylim([0, 4096])



    def OD(self, gui):
        pass # will be implemented
        
            # # Make a copy of the current row. (Assuming self.IntMsg contains numbers.)
            # dataCopy = self.IntMsg.copy()  
            # # Get the group key (first element) for the current row.
            # group_key = dataCopy[0]
            
            # # Add the row to our collection, accumulating the rows that share the same group key.
            # if group_key not in self.grouped_rows:
            #     self.grouped_rows[group_key] = []
            # self.grouped_rows[group_key].append(dataCopy)
            
            # # Now, average the rows in the group. We assume all rows have the same length.
            # n_rows = len(self.grouped_rows[group_key])
            # num_columns = len(dataCopy)
            # # Initialize a sum list with zeros
            # sums = [0] * num_columns
            
            # for row in self.grouped_rows[group_key]:
            #     for i in range(num_columns):
            #         sums[i] += row[i]
            
            # # Compute the average for each column.
            # avg_row = [s / n_rows for s in sums]
            
            # # # For debugging, print the grouped rows and the computed average row.
            # # print(f"[DEBUG] Group {group_key}: {self.grouped_rows[group_key]}")
            # # print(f"[DEBUG] Average for group {group_key}: {avg_row}")

            # # # You might choose to return the average,
            # # # or update the GUI with the averaged result.
            # # gui.chart.plot(gui.x, avg_row[gui.yindx], color=gui.color,
            # #     dash_capstyle='projecting', linewidth=1)
            # # #print(avg_row[gui.yindx])
            # y_val = avg_row[gui.yindx]
            # y_values = [y_val] * len(gui.x)
            # gui.chart.plot(gui.x, y_values, color=gui.color, dash_capstyle='projecting', linewidth=1)
                    