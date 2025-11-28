"""
DXF to Points Converter

This script converts DXF file entities (lines, polylines, circles, arcs) into point clouds
and exports them to CSV format.

Prerequisites:
    Install required libraries using pip:
    
    pip install ezdxf
    
    For Windows users, you can run:
    python -m pip install ezdxf
"""
import ezdxf
import sys
import math
import os
import csv

def load_dxf_document(dxf_file):
    """Load and return DXF document. Exit on failure."""
    try:
        return ezdxf.readfile(dxf_file)
    except Exception as e:
        print(f"Error loading DXF file: {e}")
        sys.exit(1)

def scan_dxf_metadata(doc):
    """Scan DXF document and return metadata summary."""
    msp = doc.modelspace()
    
    metadata = {
        'filename': doc.filename,
        'dxf_version': doc.dxfversion,
        'total_entities': len(msp),
        'lines': len(msp.query('LINE')),
        'circles': len(msp.query('CIRCLE')),
        'arcs': len(msp.query('ARC')),
        'polylines': len(msp.query('LWPOLYLINE')),
        'text': len(msp.query('TEXT')),
        'layers': len(doc.layers)
    }
    
    return metadata

def print_metadata(metadata):
    """Print metadata summary."""
    print("\n=== DXF File Metadata ===")
    print(f"File: {metadata['filename']}")
    print(f"DXF Version: {metadata['dxf_version']}")
    print(f"Total Entities: {metadata['total_entities']}")
    print(f"Lines: {metadata['lines']}")
    print(f"Circles: {metadata['circles']}")
    print(f"Arcs: {metadata['arcs']}")
    print(f"Polylines: {metadata['polylines']}")
    print(f"Text: {metadata['text']}")
    print(f"Layers: {metadata['layers']}")
    print("========================\n")

def _parse_selection(selection, max_index):
    """Parse user selection like '1,3-5' or 'all' into set of indices (1-based)."""
    selection = selection.strip().lower()
    if selection == 'all' or selection == '*':
        return set(range(1, max_index + 1))
    indices = set()
    for part in selection.split(','):
        part = part.strip()
        if not part:
            continue
        if '-' in part:
            a, b = part.split('-', 1)
            try:
                a_i = int(a); b_i = int(b)
            except ValueError:
                continue
            if a_i > b_i:
                a_i, b_i = b_i, a_i
            for i in range(max(1, a_i), min(max_index, b_i) + 1):
                indices.add(i)
        else:
            try:
                i = int(part)
            except ValueError:
                continue
            if 1 <= i <= max_index:
                indices.add(i)
    return indices

def list_entity_types(doc):
    """Return ordered list of (entity_name, count, query_name) for known types in modelspace."""
    msp = doc.modelspace()
    types = [
        ("LINE", len(msp.query('LINE')), 'LINE'),
        ("LWPOLYLINE", len(msp.query('LWPOLYLINE')), 'LWPOLYLINE'),
        ("POLYLINE", len(msp.query('POLYLINE')), 'POLYLINE'),
        ("CIRCLE", len(msp.query('CIRCLE')), 'CIRCLE'),
        ("ARC", len(msp.query('ARC')), 'ARC'),
        ("TEXT", len(msp.query('TEXT')), 'TEXT'),
    ]
    # filter out zero-count entries for cleaner prompt
    return [t for t in types if t[1] > 0]

def sample_line(ent, resolution):
    start = ent.dxf.start
    end = ent.dxf.end
    dx = end.x - start.x
    dy = end.y - start.y
    dz = end.z - start.z
    length = math.hypot(math.hypot(dx, dy), dz)
    steps = max(1, int(length / resolution))
    pts = []
    for i in range(steps + 1):
        f = i / steps
        pts.append((start.x + dx * f, start.y + dy * f, start.z + dz * f))
    return pts

def sample_lwpolyline(ent, resolution):
    pts = []
    try:
        vertices = list(ent.get_points('xy'))
    except Exception:
        try:
            vertices = [v for v in ent]
        except Exception:
            vertices = []
    verts3 = []
    for v in vertices:
        if isinstance(v, (list, tuple)):
            if len(v) >= 2:
                x, y = v[0], v[1]
                z = v[2] if len(v) > 2 else 0.0
            else:
                continue
        else:
            continue
        verts3.append((x, y, z))
    for a, b in zip(verts3, verts3[1:]):
        dx = b[0] - a[0]; dy = b[1] - a[1]; dz = b[2] - a[2]
        length = math.hypot(math.hypot(dx, dy), dz)
        steps = max(1, int(length / resolution))
        for i in range(steps):
            f = i / steps
            pts.append((a[0] + dx * f, a[1] + dy * f, a[2] + dz * f))
    if verts3:
        pts.append(verts3[-1])
    return pts

def sample_polyline(ent, resolution):
    pts = []
    try:
        verts = [v.dxf.location for v in ent.vertices()]
        verts3 = [(p.x, p.y, getattr(p, 'z', 0.0)) for p in verts]
    except Exception:
        return pts
    for a, b in zip(verts3, verts3[1:]):
        dx = b[0] - a[0]; dy = b[1] - a[1]; dz = b[2] - a[2]
        length = math.hypot(math.hypot(dx, dy), dz)
        steps = max(1, int(length / resolution))
        for i in range(steps):
            f = i / steps
            pts.append((a[0] + dx * f, a[1] + dy * f, a[2] + dz * f))
    if verts3:
        pts.append(verts3[-1])
    return pts

def sample_circle(ent, resolution):
    center = ent.dxf.center
    r = ent.dxf.radius
    circumference = 2 * math.pi * r
    steps = max(8, int(circumference / resolution))
    pts = []
    for i in range(steps):
        theta = (i / steps) * 2 * math.pi
        x = center.x + r * math.cos(theta)
        y = center.y + r * math.sin(theta)
        z = getattr(center, 'z', 0.0)
        pts.append((x, y, z))
    return pts

def sample_arc(ent, resolution):
    center = ent.dxf.center
    r = ent.dxf.radius
    start_deg = ent.dxf.start_angle
    end_deg = ent.dxf.end_angle
    start = math.radians(start_deg)
    end = math.radians(end_deg)
    sweep = end - start
    if sweep <= 0:
        sweep += 2 * math.pi
    arc_length = abs(r * sweep)
    steps = max(4, int(arc_length / resolution))
    pts = []
    for i in range(steps + 1):
        theta = start + (i / steps) * sweep
        x = center.x + r * math.cos(theta)
        y = center.y + r * math.sin(theta)
        z = getattr(center, 'z', 0.0)
        pts.append((x, y, z))
    return pts

def dxf_to_points(doc, resolution, selected_types):
    """Convert selected entity types to point cloud."""
    msp = doc.modelspace()
    points = []

    qmap = {
        'LINE': lambda e: sample_line(e, resolution),
        'LWPOLYLINE': lambda e: sample_lwpolyline(e, resolution),
        'POLYLINE': lambda e: sample_polyline(e, resolution),
        'CIRCLE': lambda e: sample_circle(e, resolution),
        'ARC': lambda e: sample_arc(e, resolution),
    }

    for etype in selected_types:
        try:
            for ent in msp.query(etype):
                try:
                    pts = qmap.get(etype, lambda e: [])(ent)
                    for pt in pts:
                        try:
                            x = float(pt[0]); y = float(pt[1]); z = float(pt[2])
                        except Exception:
                            try:
                                coords = list(pt)
                                x = float(coords[0]); y = float(coords[1])
                                z = float(coords[2]) if len(coords) > 2 else 0.0
                            except Exception:
                                continue
                        points.append((x, y, z))
                except Exception:
                    continue
        except Exception:
            continue

    return points

def export_points_csv(points, output_path):
    """Export list of (x,y,z) tuples to CSV with 6-decimal formatting."""
    try:
        out_dir = os.path.dirname(output_path)
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        with open(output_path, 'w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['x', 'y', 'z'])
            for x, y, z in points:
                writer.writerow([f'{x:.6f}', f'{y:.6f}', f'{z:.6f}'])
    except Exception as e:
        print(f"Error exporting CSV: {e}")
        sys.exit(1)

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python dxf2points.py <dxf_file_path> <resolution>")
        sys.exit(1)
    
    dxf_file_path = sys.argv[1]
    try:
        resolution = float(sys.argv[2])
        if resolution <= 0:
            print("Error: Resolution must be a positive number.")
            sys.exit(1)
    except ValueError:
        print("Error: Resolution must be a valid number.")
        sys.exit(1)
    
    # Load DXF document once
    doc = load_dxf_document(dxf_file_path)
    
    # Scan and display metadata
    metadata = scan_dxf_metadata(doc)
    print_metadata(metadata)
    
    # List available entity types
    available = list_entity_types(doc)
    if not available:
        print("No supported entity types found to convert.")
        sys.exit(0)

    print("Select which entity types to convert (enter indices, ranges or 'all'):")
    for i, (name, count, qname) in enumerate(available, start=1):
        print(f"  {i}: {name} ({count})")
    sel = input("Enter selection (e.g. 1,3-4 or all): ").strip()
    indices = _parse_selection(sel, len(available))
    if not indices:
        print("No valid selection made. Exiting.")
        sys.exit(0)
    selected_query_types = [available[i-1][2] for i in sorted(indices)]
    print(f"Converting entity types: {', '.join(selected_query_types)}")

    # Generate points only for selected types
    points = dxf_to_points(doc, resolution, selected_query_types)
    
    if not points:
        print("No points generated from selected entities.")
        sys.exit(0)
    
    print(f"\nGenerated {len(points)} points")
    for p in points[:20]:
        print(f"{p[0]:.6f}, {p[1]:.6f}, {p[2]:.6f}")
    if len(points) > 20:
        print("... (truncated)")

    # Export to CSV
    default_csv = os.path.splitext(os.path.basename(dxf_file_path))[0] + "_points.csv"
    out_path = input(f"\nEnter CSV output file path [{default_csv}]: ").strip()
    if not out_path:
        out_path = default_csv
    if not os.path.isabs(out_path):
        out_path = os.path.join(os.getcwd(), out_path)
    
    export_points_csv(points, out_path)
    print(f"Saved {len(points)} points to: {out_path}")