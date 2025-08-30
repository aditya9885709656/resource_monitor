import psutil, socket, time, html, csv, io, json
from http.server import BaseHTTPRequestHandler, HTTPServer
from collections import deque
from datetime import datetime, timedelta
from urllib.parse import urlparse, parse_qs
import threading
import sys

PORT = 8085
HISTORY_LIMIT = 60    # 10 minutes at 10s refresh
REFRESH_INTERVAL = 20

# Rolling series (timestamp, value)
cpu_series = deque(maxlen=HISTORY_LIMIT)
mem_series = deque(maxlen=HISTORY_LIMIT)
disk_series = deque(maxlen=HISTORY_LIMIT)
network_series = deque(maxlen=HISTORY_LIMIT)  # bytes/sec

# Rolling snapshots for history tables
cpu_history = deque(maxlen=HISTORY_LIMIT)
mem_history = deque(maxlen=HISTORY_LIMIT)

# Network tracking
last_network_io = None
last_network_time = None

def bytes_to_gb(b): 
    return b / (1024**3)

def bytes_to_mb(b):
    return b / (1024**2)

def format_bytes(bytes_val):
    """Human readable byte format"""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if bytes_val < 1024.0:
            return f"{bytes_val:.1f} {unit}"
        bytes_val /= 1024.0
    return f"{bytes_val:.1f} PB"

def format_uptime(seconds):
    """Format uptime in a readable way"""
    days, remainder = divmod(int(seconds), 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, _ = divmod(remainder, 60)
    
    if days > 0:
        return f"{days}d {hours}h {minutes}m"
    elif hours > 0:
        return f"{hours}h {minutes}m"
    else:
        return f"{minutes}m"

def get_system_info():
    """Get comprehensive system information"""
    try:
        boot_time = psutil.boot_time()
        cpu_count = psutil.cpu_count()
        cpu_count_logical = psutil.cpu_count(logical=True)
        cpu_freq = psutil.cpu_freq()
        
        memory = psutil.virtual_memory()
        swap = psutil.swap_memory()
        
        # Disk usage for root partition
        disk = psutil.disk_usage('/')
        
        return {
            'hostname': socket.gethostname(),
            'platform': sys.platform,
            'uptime_seconds': time.time() - boot_time,
            'cpu_count_physical': cpu_count,
            'cpu_count_logical': cpu_count_logical,
            'cpu_freq_current': cpu_freq.current if cpu_freq else 0,
            'cpu_freq_max': cpu_freq.max if cpu_freq else 0,
            'memory_total': memory.total,
            'memory_available': memory.available,
            'memory_used': memory.used,
            'memory_percent': memory.percent,
            'swap_total': swap.total,
            'swap_used': swap.used,
            'swap_percent': swap.percent,
            'disk_total': disk.total,
            'disk_used': disk.used,
            'disk_free': disk.free,
            'disk_percent': disk.used / disk.total * 100,
        }
    except Exception as e:
        print(f"Error getting system info: {e}")
        return {}

def get_network_speed():
    """Calculate network I/O speed"""
    global last_network_io, last_network_time
    
    try:
        current_io = psutil.net_io_counters()
        current_time = time.time()
        
        if last_network_io and last_network_time:
            time_delta = current_time - last_network_time
            bytes_sent = current_io.bytes_sent - last_network_io.bytes_sent
            bytes_recv = current_io.bytes_recv - last_network_io.bytes_recv
            
            speed = (bytes_sent + bytes_recv) / time_delta if time_delta > 0 else 0
        else:
            speed = 0
            
        last_network_io = current_io
        last_network_time = current_time
        return speed
    except:
        return 0

def usage_color(p, levels=(70, 85)):
    """Return color based on usage percentage"""
    if p < levels[0]:
        return "#10B981"  # Green
    elif p < levels[1]:
        return "#F59E0B"  # Yellow
    else:
        return "#EF4444"  # Red

def render_line_svg(title, series, color="#10B981", width=700, height=180, y_max=None, unit="%"):
    """Render SVG line chart with improved styling"""
    data = list(series)
    if not data:
        return f"""
        <div class="chart-container">
            <h3 class="chart-title">{title}</h3>
            <div class="no-data">No data available yet</div>
        </div>
        """

    values = [v for _, v in data if v is not None]
    if not values:
        return f"""
        <div class="chart-container">
            <h3 class="chart-title">{title}</h3>
            <div class="no-data">No valid data points</div>
        </div>
        """

    max_val = max(values)
    min_val = min(values)
    
    # Auto-scale Y axis
    if y_max is None:
        if unit == "%":
            y_max = max(100, ((int(max_val / 10) + 1) * 10))
        else:
            y_max = max_val * 1.1 if max_val > 0 else 1

    pad_l, pad_r, pad_t, pad_b = 50, 20, 20, 30
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b
    step_x = plot_w / (len(data) - 1) if len(data) > 1 else plot_w

    # Generate points
    points = []
    for i, (ts, val) in enumerate(data):
        if val is None:
            continue
        v = max(0.0, min(y_max, val))
        x = pad_l + i * step_x
        y = pad_t + (1 - v / y_max) * plot_h
        points.append((x, y, ts, val))

    if not points:
        return f"""
        <div class="chart-container">
            <h3 class="chart-title">{title}</h3>
            <div class="no-data">No valid data points</div>
        </div>
        """

    # Create path
    path = f"M{points[0][0]:.1f},{points[0][1]:.1f}"
    for x, y, _, _ in points[1:]:
        path += f" L{x:.1f},{y:.1f}"

    # Grid lines and labels
    num_ticks = 5
    tick_step = y_max / num_ticks
    grid_lines = ""
    y_labels = ""
    
    for i in range(num_ticks + 1):
        tick_val = i * tick_step
        y_pos = pad_t + (1 - tick_val / y_max) * plot_h
        
        grid_lines += f'<line x1="{pad_l}" y1="{y_pos:.1f}" x2="{width-pad_r}" y2="{y_pos:.1f}" stroke="#374151" stroke-opacity="0.3" stroke-dasharray="2,2"/>'
        
        if unit == "%":
            label = f"{tick_val:.0f}%"
        else:
            label = format_bytes(tick_val) if tick_val > 1024 else f"{tick_val:.1f}"
            
        y_labels += f'<text x="{pad_l-8}" y="{y_pos+4:.1f}" fill="var(--text-secondary)" font-size="11" text-anchor="end">{label}</text>'

    # Data points with tooltips
    circles = ""
    for x, y, ts, val in points:
        if unit == "%":
            tooltip = f"{ts}: {val:.1f}%"
        else:
            tooltip = f"{ts}: {format_bytes(val)}"
        circles += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="{color}" stroke="white" stroke-width="1"><title>{tooltip}</title></circle>'

    # Time labels
    time_labels = ""
    if len(data) >= 2:
        time_labels = f"""
        <text x="{pad_l}" y="{height-8}" fill="var(--text-secondary)" font-size="10">{data[0][0]}</text>
        <text x="{width-pad_r}" y="{height-8}" fill="var(--text-secondary)" font-size="10" text-anchor="end">{data[-1][0]}</text>
        """

    return f"""
    <div class="chart-container">
        <h3 class="chart-title">{title}</h3>
        <svg width="{width}" height="{height}" class="chart-svg">
            <defs>
                <linearGradient id="gradient-{hash(title)}" x1="0%" y1="0%" x2="0%" y2="100%">
                    <stop offset="0%" style="stop-color:{color};stop-opacity:0.1"/>
                    <stop offset="100%" style="stop-color:{color};stop-opacity:0"/>
                </linearGradient>
            </defs>
            <rect x="0" y="0" width="{width}" height="{height}" fill="transparent"/>
            {grid_lines}
            {y_labels}
            <path d="{path}" fill="none" stroke="{color}" stroke-width="2.5" stroke-linecap="round"/>
            <path d="{path} L{points[-1][0]:.1f},{pad_t+plot_h} L{points[0][0]:.1f},{pad_t+plot_h} Z" fill="url(#gradient-{hash(title)})"/>
            {circles}
            {time_labels}
            <line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t+plot_h}" stroke="var(--border-color)" stroke-width="1"/>
            <line x1="{pad_l}" y1="{pad_t+plot_h}" x2="{width-pad_r}" y2="{pad_t+plot_h}" stroke="var(--border-color)" stroke-width="1"/>
        </svg>
    </div>
    """

def get_top_processes(by="cpu", limit=8):
    """Get top processes with better error handling"""
    procs = []
    ts = time.strftime("%H:%M:%S")
    
    for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'cmdline', 'status', 'create_time']):
        try:
            info = p.info
            val = info['cpu_percent'] if by == "cpu" else info['memory_percent']
            
            # Skip processes with 0 usage for CPU
            if by == "cpu" and val == 0:
                continue
                
            cmd = " ".join(info['cmdline']) if info['cmdline'] else info['name']
            status = info.get('status', 'unknown')
            create_time = datetime.fromtimestamp(info['create_time']).strftime('%H:%M:%S') if info.get('create_time') else 'N/A'
            
            procs.append((ts, info['pid'], info['name'], val, cmd, status, create_time))
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    
    procs.sort(key=lambda x: x[3], reverse=True)
    return procs[:limit]

def avg_max_min(series):
    """Calculate average, max, and min from series"""
    vals = [v for _, v in series if v is not None]
    if not vals:
        return (0.0, 0.0, 0.0)
    return (sum(vals) / len(vals), max(vals), min(vals))

class SysMonitorHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        """Disable all HTTP request logging"""
        pass

    def _send_bytes(self, data: bytes, content_type: str, filename: str):
        """Send binary data as response"""
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _export_data(self, data_type: str, format_type: str):
        """Export data in CSV or JSON format"""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        if data_type.startswith('series_'):
            metric = data_type.split('_')[1]
            series = cpu_series if metric == "cpu" else mem_series if metric == "memory" else disk_series if metric == "disk" else network_series
            
            if format_type == "json":
                payload = [{"timestamp": ts, "value": v} for ts, v in series]
                data = json.dumps(payload, indent=2).encode("utf-8")
                self._send_bytes(data, "application/json", f"{metric}_series_{timestamp}.json")
            else:
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(["timestamp", "value"])
                for ts, v in series:
                    w.writerow([ts, f"{v:.2f}"])
                self._send_bytes(buf.getvalue().encode("utf-8"), "text/csv", f"{metric}_series_{timestamp}.csv")
                
        elif data_type.startswith('history_'):
            metric = data_type.split('_')[1]
            history = cpu_history if metric == "cpu" else mem_history
            rows = []
            for snapshot in history:
                rows.extend(snapshot)
                
            if format_type == "json":
                payload = [
                    {
                        "timestamp": ts, "pid": pid, "name": name, "value": val, 
                        "command": cmd, "status": status, "create_time": create_time
                    }
                    for (ts, pid, name, val, cmd, status, create_time) in rows
                ]
                data = json.dumps(payload, indent=2).encode("utf-8")
                self._send_bytes(data, "application/json", f"{metric}_history_{timestamp}.json")
            else:
                buf = io.StringIO()
                w = csv.writer(buf)
                w.writerow(["timestamp", "pid", "name", "value", "command", "status", "create_time"])
                for ts, pid, name, val, cmd, status, create_time in rows:
                    w.writerow([ts, pid, name, f"{val:.2f}", cmd, status, create_time])
                self._send_bytes(buf.getvalue().encode("utf-8"), "text/csv", f"{metric}_history_{timestamp}.csv")

    def do_GET(self):
        parsed = urlparse(self.path)
        
        # Handle API endpoints
        if parsed.path == "/api/data":
            self._handle_api_data()
            return
        elif parsed.path == "/export":
            qs = parse_qs(parsed.query)
            data_type = qs.get("type", ["series_cpu"])[0]
            format_type = qs.get("format", ["csv"])[0]
            self._export_data(data_type, format_type)
            return

        # Main dashboard
        self._serve_dashboard()

    def _handle_api_data(self):
        """Serve real-time data as JSON"""
        try:
            system_info = get_system_info()
            cpu_avg, cpu_max, cpu_min = avg_max_min(cpu_series)
            mem_avg, mem_max, mem_min = avg_max_min(mem_series)
            disk_avg, disk_max, disk_min = avg_max_min(disk_series)
            net_avg, net_max, net_min = avg_max_min(network_series)
            
            data = {
                'timestamp': time.strftime('%Y-%m-%d %H:%M:%S'),
                'system_info': system_info,
                'current_stats': {
                    'cpu': cpu_series[-1][1] if cpu_series else 0,
                    'memory': mem_series[-1][1] if mem_series else 0,
                    'disk': disk_series[-1][1] if disk_series else 0,
                    'network': network_series[-1][1] if network_series else 0,
                },
                'stats_5min': {
                    'cpu': {'avg': cpu_avg, 'max': cpu_max, 'min': cpu_min},
                    'memory': {'avg': mem_avg, 'max': mem_max, 'min': mem_min},
                    'disk': {'avg': disk_avg, 'max': disk_max, 'min': disk_min},
                    'network': {'avg': net_avg, 'max': net_max, 'min': net_min},
                }
            }
            
            response = json.dumps(data, indent=2)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(response.encode('utf-8'))
        except Exception as e:
            self.send_error(500, f"Internal server error: {e}")

    def _serve_dashboard(self):
        """Serve the main dashboard HTML"""
        try:
            # Get current system metrics
            system_info = get_system_info()
            now_ts = time.strftime("%H:%M:%S")
            
            # CPU metrics
            cpu_total = psutil.cpu_percent(interval=0.1)
            per_core = psutil.cpu_percent(interval=0.1, percpu=True)
            
            # Memory metrics
            mem = psutil.virtual_memory()
            
            # Disk metrics  
            disk = psutil.disk_usage('/')
            disk_percent = (disk.used / disk.total) * 100
            
            # Network speed
            network_speed = get_network_speed()
            
            # Update series
            cpu_series.append((now_ts, cpu_total))
            mem_series.append((now_ts, mem.percent))
            disk_series.append((now_ts, disk_percent))
            network_series.append((now_ts, network_speed))
            
            # Calculate rolling stats
            cpu_avg, cpu_max, cpu_min = avg_max_min(cpu_series)
            mem_avg, mem_max, mem_min = avg_max_min(mem_series)
            disk_avg, disk_max, disk_min = avg_max_min(disk_series)
            net_avg, net_max, net_min = avg_max_min(network_series)
            
            # Get top processes
            top_cpu = get_top_processes("cpu", 8)
            top_mem = get_top_processes("memory", 8)
            cpu_history.append(top_cpu)
            mem_history.append(top_mem)
            
            # Render HTML
            html_content = self._generate_html(
                system_info, now_ts, cpu_total, per_core, mem, disk, disk_percent,
                network_speed, cpu_avg, cpu_max, cpu_min, mem_avg, mem_max, mem_min,
                disk_avg, disk_max, disk_min, net_avg, net_max, net_min,
                top_cpu, top_mem
            )
            
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(html_content.encode('utf-8'))
            
        except Exception as e:
            self.send_error(500, f"Internal server error: {e}")

    def _generate_html(self, system_info, now_ts, cpu_total, per_core, mem, disk, disk_percent,
                      network_speed, cpu_avg, cpu_max, cpu_min, mem_avg, mem_max, mem_min,
                      disk_avg, disk_max, disk_min, net_avg, net_max, net_min, top_cpu, top_mem):
        """Generate the complete HTML dashboard"""
        
        def render_metric_card(title, current, avg, max_val, min_val, unit="", color_thresholds=(70, 85)):
            color = usage_color(current, color_thresholds)
            return f"""
            <div class="metric-card">
                <div class="metric-header">
                    <h3>{title}</h3>
                    <div class="metric-current" style="color: {color}">{current:.1f}{unit}</div>
                </div>
                <div class="metric-stats">
                    <div class="stat-item">
                        <span class="stat-label">Average</span>
                        <span class="stat-value">{avg:.1f}{unit}</span>
                    </div>
                    <div class="stat-item">
                        <span class="stat-label">Maximum</span>
                        <span class="stat-value">{max_val:.1f}{unit}</span>
                    </div>
                    <div class="stat-item">
                        <span class="stat-label">Minimum</span>
                        <span class="stat-value">{min_val:.1f}{unit}</span>
                    </div>
                </div>
            </div>
            """

        def render_system_info_card(info):
            uptime_str = format_uptime(info.get('uptime_seconds', 0))
            return f"""
            <div class="info-card">
                <h3>System Information</h3>
                <div class="info-grid">
                    <div class="info-item">
                        <span class="info-label">Hostname</span>
                        <span class="info-value">{info.get('hostname', 'Unknown')}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">Platform</span>
                        <span class="info-value">{info.get('platform', 'Unknown')}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">Uptime</span>
                        <span class="info-value">{uptime_str}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">CPU Cores</span>
                        <span class="info-value">{info.get('cpu_count_physical', 0)} physical, {info.get('cpu_count_logical', 0)} logical</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">CPU Frequency</span>
                        <span class="info-value">{info.get('cpu_freq_current', 0):.0f} / {info.get('cpu_freq_max', 0):.0f} MHz</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">Total Memory</span>
                        <span class="info-value">{format_bytes(info.get('memory_total', 0))}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">Available Memory</span>
                        <span class="info-value">{format_bytes(info.get('memory_available', 0))}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">Total Disk</span>
                        <span class="info-value">{format_bytes(info.get('disk_total', 0))}</span>
                    </div>
                    <div class="info-item">
                        <span class="info-label">Free Disk</span>
                        <span class="info-value">{format_bytes(info.get('disk_free', 0))}</span>
                    </div>
                </div>
            </div>
            """

        def render_core_grid(cores):
            grid_html = '<div class="core-grid">'
            for i, val in enumerate(cores):
                color = usage_color(val)
                grid_html += f"""
                <div class="core-item">
                    <div class="core-label">Core {i}</div>
                    <div class="core-bar">
                        <div class="core-bar-fill" style="width: {min(val, 100)}%; background-color: {color}"></div>
                    </div>
                    <div class="core-value">{val:.1f}%</div>
                </div>
                """
            grid_html += '</div>'
            return grid_html

        def render_process_table(processes, metric):
            if not processes:
                return f'<div class="no-data">No {metric.lower()} processes to display</div>'
                
            table_html = f"""
            <div class="table-container">
                <table class="process-table">
                    <thead>
                        <tr>
                            <th>PID</th>
                            <th>Name</th>
                            <th>{metric} %</th>
                            <th>Status</th>
                            <th>Started</th>
                            <th>Command</th>
                        </tr>
                    </thead>
                    <tbody>
            """
            
            for ts, pid, name, val, cmd, status, create_time in processes:
                cmd_display = html.escape(cmd)
                cmd_short = (cmd_display[:50] + "...") if len(cmd_display) > 50 else cmd_display
                
                row_class = ""
                if val >= 80:
                    row_class = "high-usage"
                elif val >= 50:
                    row_class = "medium-usage"
                
                table_html += f"""
                <tr class="{row_class}">
                    <td>{pid}</td>
                    <td class="process-name">{html.escape(name)}</td>
                    <td class="usage-cell">{val:.1f}%</td>
                    <td class="status-cell">{status}</td>
                    <td>{create_time}</td>
                    <td class="command-cell" title="{cmd_display}">{cmd_short}</td>
                </tr>
                """
            
            table_html += """
                    </tbody>
                </table>
            </div>
            """
            return table_html

        # Network speed formatting
        net_current_display = format_bytes(network_speed) + "/s" if network_speed > 0 else "0 B/s"
        net_avg_display = format_bytes(net_avg) + "/s" if net_avg > 0 else "0 B/s"
        net_max_display = format_bytes(net_max) + "/s" if net_max > 0 else "0 B/s"
        net_min_display = format_bytes(net_min) + "/s" if net_min > 0 else "0 B/s"

        return f"""
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>System Monitor - {system_info.get('hostname', 'Unknown')}</title>
            <meta http-equiv="refresh" content="{REFRESH_INTERVAL}">
            <style>
                :root {{
                    --bg-primary: #0f172a;
                    --bg-secondary: #1e293b;
                    --bg-tertiary: #334155;
                    --text-primary: #f8fafc;
                    --text-secondary: #cbd5e1;
                    --text-muted: #64748b;
                    --accent-primary: #10b981;
                    --accent-warning: #f59e0b;
                    --accent-danger: #ef4444;
                    --border-color: #475569;
                    --shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
                    --shadow-lg: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05);
                }}
                
                body.light {{
                    --bg-primary: #f8fafc;
                    --bg-secondary: #ffffff;
                    --bg-tertiary: #f1f5f9;
                    --text-primary: #0f172a;
                    --text-secondary: #334155;
                    --text-muted: #64748b;
                    --border-color: #e2e8f0;
                }}
                
                * {{
                    box-sizing: border-box;
                    margin: 0;
                    padding: 0;
                }}
                
                body {{
                    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                    background: var(--bg-primary);
                    color: var(--text-primary);
                    line-height: 1.6;
                    padding: 1rem;
                    transition: all 0.3s ease;
                }}
                
                .header {{
                    text-align: center;
                    margin-bottom: 2rem;
                    padding: 1.5rem;
                    background: var(--bg-secondary);
                    border-radius: 12px;
                    box-shadow: var(--shadow);
                }}
                
                .header h1 {{
                    font-size: 2rem;
                    font-weight: 700;
                    margin-bottom: 0.5rem;
                    background: linear-gradient(135deg, var(--accent-primary), var(--accent-warning));
                    -webkit-background-clip: text;
                    -webkit-text-fill-color: transparent;
                    background-clip: text;
                }}
                
                .header-info {{
                    color: var(--text-secondary);
                    font-size: 0.9rem;
                }}
                
                .controls {{
                    display: flex;
                    gap: 0.5rem;
                    justify-content: center;
                    flex-wrap: wrap;
                    margin-top: 1rem;
                }}
                
                .btn {{
                    padding: 0.5rem 1rem;
                    background: var(--bg-tertiary);
                    color: var(--text-primary);
                    border: 1px solid var(--border-color);
                    border-radius: 6px;
                    text-decoration: none;
                    font-size: 0.9rem;
                    transition: all 0.2s ease;
                    cursor: pointer;
                }}
                
                .btn:hover {{
                    background: var(--accent-primary);
                    color: white;
                    transform: translateY(-1px);
                    box-shadow: var(--shadow);
                }}
                
                .btn-primary {{
                    background: var(--accent-primary);
                    color: white;
                }}
                
                .metrics-grid {{
                    display: grid;
                    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
                    gap: 1.5rem;
                    margin-bottom: 2rem;
                }}
                
                .metric-card {{
                    background: var(--bg-secondary);
                    border-radius: 12px;
                    padding: 1.5rem;
                    box-shadow: var(--shadow);
                    border: 1px solid var(--border-color);
                }}
                
                .metric-header {{
                    display: flex;
                    justify-content: space-between;
                    align-items: center;
                    margin-bottom: 1rem;
                }}
                
                .metric-header h3 {{
                    font-size: 1.1rem;
                    font-weight: 600;
                    color: var(--text-secondary);
                }}
                
                .metric-current {{
                    font-size: 2rem;
                    font-weight: 700;
                }}
                
                .metric-stats {{
                    display: grid;
                    grid-template-columns: repeat(3, 1fr);
                    gap: 1rem;
                }}
                
                .stat-item {{
                    text-align: center;
                }}
                
                .stat-label {{
                    display: block;
                    font-size: 0.8rem;
                    color: var(--text-muted);
                    margin-bottom: 0.25rem;
                }}
                
                .stat-value {{
                    font-size: 1.1rem;
                    font-weight: 600;
                    color: var(--text-primary);
                }}
                
                .info-card {{
                    background: var(--bg-secondary);
                    border-radius: 12px;
                    padding: 1.5rem;
                    box-shadow: var(--shadow);
                    border: 1px solid var(--border-color);
                    margin-bottom: 2rem;
                }}
                
                .info-card h3 {{
                    font-size: 1.2rem;
                    font-weight: 600;
                    margin-bottom: 1rem;
                    color: var(--text-primary);
                }}
                
                .info-grid {{
                    display: grid;
                    grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
                    gap: 1rem;
                }}
                
                .info-item {{
                    display: flex;
                    justify-content: space-between;
                    align-items: center;
                    padding: 0.5rem 0;
                    border-bottom: 1px solid var(--border-color);
                }}
                
                .info-item:last-child {{
                    border-bottom: none;
                }}
                
                .info-label {{
                    color: var(--text-secondary);
                    font-weight: 500;
                }}
                
                .info-value {{
                    color: var(--text-primary);
                    font-weight: 600;
                }}
                
                .section {{
                    margin-bottom: 2rem;
                }}
                
                .section-title {{
                    font-size: 1.3rem;
                    font-weight: 600;
                    margin-bottom: 1rem;
                    color: var(--text-primary);
                }}
                
                .core-grid {{
                    display: grid;
                    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
                    gap: 1rem;
                    background: var(--bg-secondary);
                    padding: 1.5rem;
                    border-radius: 12px;
                    box-shadow: var(--shadow);
                    border: 1px solid var(--border-color);
                }}
                
                .core-item {{
                    text-align: center;
                }}
                
                .core-label {{
                    font-size: 0.8rem;
                    color: var(--text-muted);
                    margin-bottom: 0.5rem;
                }}
                
                .core-bar {{
                    height: 8px;
                    background: var(--bg-tertiary);
                    border-radius: 4px;
                    overflow: hidden;
                    margin-bottom: 0.5rem;
                }}
                
                .core-bar-fill {{
                    height: 100%;
                    transition: width 0.3s ease;
                }}
                
                .core-value {{
                    font-size: 0.9rem;
                    font-weight: 600;
                    color: var(--text-primary);
                }}
                
                .charts-grid {{
                    display: grid;
                    grid-template-columns: repeat(auto-fit, minmax(600px, 1fr));
                    gap: 2rem;
                    margin-bottom: 2rem;
                }}
                
                .chart-container {{
                    background: var(--bg-secondary);
                    border-radius: 12px;
                    padding: 1.5rem;
                    box-shadow: var(--shadow);
                    border: 1px solid var(--border-color);
                }}
                
                .chart-title {{
                    font-size: 1.1rem;
                    font-weight: 600;
                    margin-bottom: 1rem;
                    color: var(--text-primary);
                }}
                
                .chart-svg {{
                    width: 100%;
                    height: auto;
                }}
                
                .no-data {{
                    text-align: center;
                    color: var(--text-muted);
                    padding: 2rem;
                    font-style: italic;
                }}
                
                .process-section {{
                    background: var(--bg-secondary);
                    border-radius: 12px;
                    padding: 1.5rem;
                    box-shadow: var(--shadow);
                    border: 1px solid var(--border-color);
                    margin-bottom: 1.5rem;
                }}
                
                .process-section h3 {{
                    font-size: 1.2rem;
                    font-weight: 600;
                    margin-bottom: 1rem;
                    color: var(--text-primary);
                }}
                
                .table-container {{
                    overflow-x: auto;
                    border-radius: 8px;
                    border: 1px solid var(--border-color);
                }}
                
                .process-table {{
                    width: 100%;
                    border-collapse: collapse;
                    font-size: 0.9rem;
                }}
                
                .process-table th {{
                    background: var(--bg-tertiary);
                    color: var(--text-primary);
                    font-weight: 600;
                    padding: 0.75rem;
                    text-align: left;
                    border-bottom: 1px solid var(--border-color);
                }}
                
                .process-table td {{
                    padding: 0.75rem;
                    border-bottom: 1px solid var(--border-color);
                }}
                
                .process-table tr:hover {{
                    background: var(--bg-tertiary);
                }}
                
                .process-table tr.high-usage {{
                    background-color: rgba(239, 68, 68, 0.1);
                }}
                
                .process-table tr.medium-usage {{
                    background-color: rgba(245, 158, 11, 0.1);
                }}
                
                .process-name {{
                    font-weight: 600;
                    color: var(--accent-primary);
                }}
                
                .usage-cell {{
                    font-weight: 600;
                }}
                
                .status-cell {{
                    text-transform: capitalize;
                    font-size: 0.8rem;
                }}
                
                .command-cell {{
                    font-family: monospace;
                    font-size: 0.8rem;
                    color: var(--text-muted);
                    max-width: 300px;
                    overflow: hidden;
                    text-overflow: ellipsis;
                    white-space: nowrap;
                }}
                
                .export-section {{
                    background: var(--bg-secondary);
                    border-radius: 12px;
                    padding: 1.5rem;
                    box-shadow: var(--shadow);
                    border: 1px solid var(--border-color);
                    margin-bottom: 1.5rem;
                }}
                
                .export-grid {{
                    display: grid;
                    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
                    gap: 0.5rem;
                }}
                
                @media (max-width: 768px) {{
                    body {{
                        padding: 0.5rem;
                    }}
                    
                    .header h1 {{
                        font-size: 1.5rem;
                    }}
                    
                    .metrics-grid {{
                        grid-template-columns: 1fr;
                    }}
                    
                    .charts-grid {{
                        grid-template-columns: 1fr;
                    }}
                    
                    .info-grid {{
                        grid-template-columns: 1fr;
                    }}
                    
                    .core-grid {{
                        grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
                    }}
                    
                    .controls {{
                        flex-direction: column;
                        align-items: center;
                    }}
                    
                    .export-grid {{
                        grid-template-columns: 1fr;
                    }}
                }}
                
                @media (prefers-reduced-motion: reduce) {{
                    * {{
                        animation-duration: 0.01ms !important;
                        animation-iteration-count: 1 !important;
                        transition-duration: 0.01ms !important;
                    }}
                }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>System Monitor</h1>
                <div class="header-info">
                    Host: {system_info.get('hostname', 'Unknown')} | 
                    Last Updated: {now_ts} | 
                    Auto-refresh: {REFRESH_INTERVAL}s
                </div>
                <div class="controls">
                    <button class="btn btn-primary" onclick="toggleTheme()">Toggle Theme</button>
                    <button class="btn" onclick="window.location.reload()">Refresh Now</button>
                    <a class="btn" href="/api/data" target="_blank">JSON API</a>
                </div>
            </div>
            
            {render_system_info_card(system_info)}
            
            <div class="metrics-grid">
                {render_metric_card("CPU Usage", cpu_total, cpu_avg, cpu_max, cpu_min, "%")}
                {render_metric_card("Memory Usage", mem.percent, mem_avg, mem_max, mem_min, "%")}
                {render_metric_card("Disk Usage", disk_percent, disk_avg, disk_max, disk_min, "%")}
                <div class="metric-card">
                    <div class="metric-header">
                        <h3>Network I/O</h3>
                        <div class="metric-current" style="color: var(--accent-primary)">{net_current_display}</div>
                    </div>
                    <div class="metric-stats">
                        <div class="stat-item">
                            <span class="stat-label">Average</span>
                            <span class="stat-value">{net_avg_display}</span>
                        </div>
                        <div class="stat-item">
                            <span class="stat-label">Maximum</span>
                            <span class="stat-value">{net_max_display}</span>
                        </div>
                        <div class="stat-item">
                            <span class="stat-label">Minimum</span>
                            <span class="stat-value">{net_min_display}</span>
                        </div>
                    </div>
                </div>
            </div>
            
            <div class="section">
                <h2 class="section-title">CPU Cores</h2>
                {render_core_grid(per_core)}
            </div>
            
            <div class="section">
                <h2 class="section-title">Performance Charts</h2>
                <div class="charts-grid">
                    {render_line_svg("CPU Usage Over Time", cpu_series, "#10B981")}
                    {render_line_svg("Memory Usage Over Time", mem_series, "#3B82F6")}
                    {render_line_svg("Disk Usage Over Time", disk_series, "#F59E0B")}
                    {render_line_svg("Network I/O Over Time", network_series, "#8B5CF6", unit="B/s")}
                </div>
            </div>
            
            <div class="section">
                <h2 class="section-title">Top Processes</h2>
                <div class="process-section">
                    <h3>Top CPU Consumers</h3>
                    {render_process_table(top_cpu, "CPU")}
                </div>
                <div class="process-section">
                    <h3>Top Memory Consumers</h3>
                    {render_process_table(top_mem, "Memory")}
                </div>
            </div>
            
            <div class="section">
                <div class="export-section">
                    <h3>Data Export</h3>
                    <p style="margin-bottom: 1rem; color: var(--text-secondary);">
                        Export system monitoring data in CSV or JSON format
                    </p>
                    <div class="export-grid">
                        <a class="btn" href="/export?type=series_network&format=csv">Network Series (CSV)</a>
                        <a class="btn" href="/export?type=history_cpu&format=csv">CPU History (CSV)</a>
                        <a class="btn" href="/export?type=history_memory&format=csv">Memory History (CSV)</a>
                    </div>
                </div>
            </div>
            
            <script>
                function toggleTheme() {{
                    document.body.classList.toggle('light');
                    try {{
                        localStorage.setItem('theme', document.body.classList.contains('light') ? 'light' : 'dark');
                    }} catch (e) {{
                        console.log('Theme persistence not available');
                    }}
                }}
                
                // Load saved theme
                (function() {{
                    try {{
                        const savedTheme = localStorage.getItem('theme');
                        if (savedTheme === 'light') {{
                            document.body.classList.add('light');
                        }}
                    }} catch (e) {{
                        console.log('Theme persistence not available');
                    }}
                }})();
                
                // Add loading states for better UX
                document.addEventListener('DOMContentLoaded', function() {{
                    const exportLinks = document.querySelectorAll('a[href^="/export"]');
                    exportLinks.forEach(link => {{
                        link.addEventListener('click', function() {{
                            const originalText = this.textContent;
                            this.textContent = 'Downloading...';
                            this.style.opacity = '0.6';
                            
                            setTimeout(() => {{
                                this.textContent = originalText;
                                this.style.opacity = '1';
                            }}, 2000);
                        }});
                    }});
                }});
                
                // Auto-scroll to new data indicator
                let lastUpdateTime = new Date().getTime();
                setInterval(function() {{
                    const currentTime = new Date().getTime();
                    if (currentTime - lastUpdateTime > {REFRESH_INTERVAL * 1000 + 1000}) {{
                        // Page hasn't refreshed as expected, show indicator
                        console.log('Auto-refresh may have failed');
                    }}
                    lastUpdateTime = currentTime;
                }}, 1000);
            </script>
        </body>
        </html>
        """

def start_server():
    """Start the HTTP server with minimal output"""
    try:
        server = HTTPServer(("0.0.0.0", PORT), SysMonitorHandler)
        print(f"System Monitor running on port {PORT}")
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
    except Exception as e:
        print(f"Server error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    start_server()