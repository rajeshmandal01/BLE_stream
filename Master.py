from GUI_Master import RootGUI, ComGui
from BLE_Com_ctrl import BLECtrl
from Data_Com_ctrl import DataMaster

# Instantiate the core components
MySerial = BLECtrl()
MyData = DataMaster()

# Pass them into RootGUI
RootMaster = RootGUI(MySerial, MyData)

# Pass into ComGui as well
ComMaster = ComGui(RootMaster.root, MySerial, MyData)

# Attach data + serial to GUI
ComMaster.attach_data(MyData)
ComMaster.attach_serial(MySerial)

# Start GUI
RootMaster.root.mainloop()
