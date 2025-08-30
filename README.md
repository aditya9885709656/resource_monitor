# Professional System Monitor

A lightweight, real-time system monitoring dashboard built with Python's standard library and psutil. Perfect for 24/7 monitoring of server resources with a clean, professional web interface.

## 🚀 Features

### Real-time Monitoring
- **CPU Usage**: Total and per-core monitoring with historical trends
- **Memory Usage**: RAM and swap utilization tracking
- **Disk Usage**: Storage capacity and usage monitoring
- **Network I/O**: Real-time network speed tracking

### Professional Dashboard
- Clean, modern web interface with dark/light theme toggle
- Responsive design that works on desktop, tablet, and mobile
- Real-time SVG charts with gradient fills and interactive tooltips
- Color-coded metrics (green/yellow/red based on usage levels)
- Auto-refresh every 20 seconds

### Process Monitoring
- Top CPU and memory consuming processes
- Process details including PID, status, start time, and command line
- Historical process data with exportable records
- Color-coded high usage alerts

### Data Export
- CSV export for network performance data
- CSV export for CPU and memory process history
- Timestamped files for easy organization
- JSON API endpoint for integration with other tools

## 📋 Requirements

- **Python 3.6+**
- **psutil library** (only external dependency)

```bash
pip install psutil
```

## 🛠 Installation & Usage

1. **Install dependencies:**
   ```bash
   pip install psutil
   ```

2. **Download the script:**
   ```bash
   # Save the script as system_monitor.py
   ```

3. **Run the monitor:**
   ```bash
   python system_monitor.py
   ```

4. **Access the dashboard:**
   - Open your browser to: `http://localhost:8085`
   - The dashboard will auto-refresh every 20 seconds

## 🔧 Configuration

Edit the constants at the top of the script to customize behavior:

```python
PORT = 8085              # Web server port
HISTORY_LIMIT = 60       # Number of data points to keep (20 minutes at 20s refresh)
REFRESH_INTERVAL = 20    # Auto-refresh interval in seconds
```

## 📊 Dashboard Sections

### System Information
- Hostname, platform, and uptime
- CPU specifications (cores, frequency)
- Memory and disk capacity details

### Metrics Overview
- Current, average, maximum, and minimum values for all metrics
- Color-coded current usage levels
- 20-minute rolling statistics

### Performance Charts
- Real-time SVG line charts for all metrics
- Interactive tooltips showing exact values
- Gradient fills and smooth animations
- Responsive grid layout

### Process Tables
- Top 8 CPU and memory consuming processes
- Process status, start time, and command details
- Historical process data tracking

## 🌐 API Endpoints

### Main Dashboard
- **GET** `/` - Main monitoring dashboard

### Data Export
- **GET** `/export?type=series_network&format=csv` - Network I/O time series
- **GET** `/export?type=history_cpu&format=csv` - CPU process history
- **GET** `/export?type=history_memory&format=csv` - Memory process history

### JSON API
- **GET** `/api/data` - Real-time system data in JSON format

## 📁 Data Structure

### Time Series Data
Each data point contains:
- `timestamp`: Time in HH:MM:SS format
- `value`: Metric value (percentage or bytes/second)

### Process History Data
Each process record contains:
- `timestamp`: When the snapshot was taken
- `pid`: Process ID
- `name`: Process name
- `value`: CPU or memory usage percentage
- `command`: Full command line
- `status`: Process status (running, sleeping, etc.)
- `create_time`: When the process started

## 🔒 Security Considerations

- **Local Access Only**: Binds to all interfaces but intended for local/internal use
- **No Authentication**: Designed for trusted environments
- **Read-only Monitoring**: Does not modify system state
- **Minimal Attack Surface**: Uses only standard library HTTP server

## 💡 Use Cases

### Development
- Monitor resource usage during application development
- Identify performance bottlenecks and resource leaks
- Track system behavior over time

### Server Administration
- 24/7 monitoring of production servers
- Historical analysis of system performance
- Quick identification of resource-intensive processes

### System Analysis
- Export data for further analysis in spreadsheet applications
- Integration with other monitoring tools via JSON API
- Long-term trend analysis

## 🐛 Troubleshooting

### Port Already in Use
```bash
# Check what's using the port
lsof -i :8085

# Change the port in the script
PORT = 8086  # Or any other available port
```

### Permission Errors
Some process information may require elevated privileges:
```bash
# Run with sudo for complete process information
sudo python system_monitor.py
```

### High CPU Usage
If the monitor itself uses too much CPU:
- Increase `REFRESH_INTERVAL` to 30 or 60 seconds
- Reduce `HISTORY_LIMIT` to store fewer data points

## 📈 Performance Impact

- **Memory Usage**: ~10-50 MB depending on history size
- **CPU Impact**: <1% on most systems
- **Network**: Minimal (only serves web requests)
- **Disk I/O**: Negligible (no file writing except exports)

## 🔄 Running 24/7

### Background Process (Linux/Mac)
```bash
# Run in background
nohup python system_monitor.py &

# Run with logging disabled
nohup python system_monitor.py > /dev/null 2>&1 &
```

### Systemd Service (Linux)
Create `/etc/systemd/system/system-monitor.service`:
```ini
[Unit]
Description=System Monitor Dashboard
After=network.target

[Service]
Type=simple
User=your-username
WorkingDirectory=/path/to/script
ExecStart=/usr/bin/python3 /path/to/system_monitor.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

Enable and start:
```bash
sudo systemctl enable system-monitor
sudo systemctl start system-monitor
```

### Windows Service
Use tools like NSSM (Non-Sucking Service Manager) to run as a Windows service.

## 📝 License

This project uses only standard Python libraries and psutil. Check psutil's license for any redistribution requirements.

## 🤝 Contributing

This is a standalone monitoring script. Feel free to modify and extend for your specific needs:
- Add new metrics (temperature, GPU usage, etc.)
- Implement alerting mechanisms  
- Add authentication for remote access
- Integrate with external monitoring systems

## ⚠️ Disclaimer

This tool is designed for monitoring purposes only. Always ensure proper security measures when deploying in production environments.