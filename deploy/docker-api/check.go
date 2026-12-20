package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"path"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
)

const (
	maxBody = 1 << 20
	reports = "/reports" // the one writable mount target (runtime/container.py)
)

var (
	version     = regexp.MustCompile(`^/v[0-9]+(\.[0-9]+)?(/|$)`)
	readable    = regexp.MustCompile(`^/(_ping|version|containers/json|networks|images/[a-zA-Z0-9][a-zA-Z0-9._/:@-]*/json)$`)
	ofContainer = regexp.MustCompile(`^/containers/([a-zA-Z0-9][a-zA-Z0-9_.-]*)(/(json|logs|stats|attach|wait|stop|kill|start))?$`)
	ofNetwork   = regexp.MustCompile(`^/networks/([a-zA-Z0-9][a-zA-Z0-9_.-]*)$`)
	// The containers paper names: its runs' runner and egress and a comparison's stages (paper/runs.py,
	// paper/compare.py), and the image probes (runtime/image.py). None of these can be read as an ID.
	ownedName = regexp.MustCompile(`^(trade-paper|runtime)-[a-zA-Z0-9_.-]+$`)
	// The containers the MCP service names (--research): a research replay's stages (replay/entry.py container_name)
	// and the image probes. runtime/image.py names every probe runtime-*, so each instance can stop the other's
	// probes too; a create still gets only its own instance's rules.
	researchName = regexp.MustCompile(`^(replay|runtime)-[a-zA-Z0-9_.-]+$`)
	anID         = regexp.MustCompile(`^[0-9a-f]{1,64}$`)             // a container's ID or a prefix of one
	liveName     = regexp.MustCompile(`^trade-live-[a-zA-Z0-9_.-]+$`) // inspected and measured, never acted on
	egress       = regexp.MustCompile(`^trade-paper-[a-z0-9][a-z0-9_.-]*-egress$`)
	paperNet     = regexp.MustCompile(`^trade-paper-[a-z0-9][a-z0-9_.-]*$`)
	nonRoot      = regexp.MustCompile(`^[1-9][0-9]*:[0-9]+$`)
	pullableTag  = regexp.MustCompile(`^[a-zA-Z0-9_.:-]+$`)
	tmpSize      = regexp.MustCompile(`^size=[1-9][0-9]*[kmg]?$`)
	// What the docker client sets on a container or a network; any other field with a value is refused.
	containerFields = fields("Image", "Cmd", "Entrypoint", "Env", "User", "Labels", "StopTimeout", "AttachStdout",
		"AttachStderr", "HostConfig")
	hostFields = fields("NetworkMode", "RestartPolicy", "AutoRemove", "CapDrop", "ReadonlyRootfs", "SecurityOpt",
		"Tmpfs", "Memory", "MemorySwap", "MemorySwappiness", "NanoCpus", "PidsLimit", "Mounts", "LogConfig")
	mountFields   = fields("Type", "Source", "Target", "ReadOnly")
	networkFields = fields("Name", "Driver", "IPAM", "Internal", "Labels")
	connectFields = fields("Container", "EndpointConfig")
	ipamFields    = fields("Driver")
	restartFields = fields("Name", "MaximumRetryCount")
	logFields     = fields("Type", "Config")
	// The /tmp options runtime/container.py sets; nosuid, noexec and a size are required.
	tmpOptions = fields("rw", "nosuid", "noexec", "nodev")
)

type object = map[string]any

func fields(names ...string) map[string]bool {
	found := map[string]bool{}
	for _, name := range names {
		found[name] = true
	}
	return found
}

type rules struct {
	repository string
	image      *regexp.Regexp
	user       string
	roots      []string
	// The MCP service's own instance: replays and image probes only, with no network (a replay stage's is none),
	// no paper container, and the engine's memory and any container's use, which its replays size their width by.
	research bool
	names    *regexp.Regexp // the container names its caller acts on: ownedName, or researchName
}

func newRules(repository, user string, roots []string, research bool) (rules, error) {
	if repository == "" || len(roots) == 0 {
		return rules{}, errors.New("--image and at least one --mount-root are required")
	}
	if !nonRoot.MatchString(user) {
		return rules{}, fmt.Errorf("--user %q is not a numeric non-root user:group", user)
	}
	for _, root := range roots {
		if !path.IsAbs(root) || path.Clean(root) != root || root == "/" {
			return rules{}, fmt.Errorf("mount root %q is not a clean absolute directory below /", root)
		}
	}
	image := regexp.MustCompile("^" + regexp.QuoteMeta(repository) + "@sha256:[0-9a-f]{64}$")
	names := ownedName
	if research {
		names = researchName
	}
	return rules{repository, image, user, roots, research, names}, nil
}

// admit decides one request. A create that passes leaves in r.Body what was checked, not what arrived.
func (p *proxy) admit(r *http.Request) error {
	route, err := route(r.URL)
	if err != nil {
		return err
	}
	read := r.Method == http.MethodGet || r.Method == http.MethodHead
	if p.rules.research && (route == "/networks" || strings.HasPrefix(route, "/networks/")) {
		return errors.New("a research replay uses no network")
	}
	if read && readable.MatchString(route) {
		return nil
	}
	if read && p.rules.research && route == "/info" {
		return nil // the engine's memory (mcp_service/tasks.py, replay/history.py engine_memory)
	}
	if found := ofContainer.FindStringSubmatch(route); found != nil && containerCalls[r.Method][found[3]] {
		if read && p.rules.research && found[3] == "stats" {
			return nil // what each running container holds: `docker stats` of them all (replay/history.py engine_memory)
		}
		if read && !p.rules.research && (found[3] == "json" || found[3] == "stats") && liveName.MatchString(found[1]) {
			return nil // paper's memory accounting reads the Live runners beside it (paper/runs.py memory_state)
		}
		return p.owned(found[1], found[3] == "start")
	}
	if found := ofNetwork.FindStringSubmatch(route); found != nil && (read || r.Method == http.MethodDelete) {
		if !paperNet.MatchString(found[1]) {
			return fmt.Errorf("network %q is not a paper run's", found[1])
		}
		return nil
	}
	if r.Method == http.MethodPost {
		switch route {
		case "/images/create":
			return p.rules.pull(r)
		case "/containers/create":
			if err := p.rules.named(r.URL.Query()); err != nil {
				return err
			}
			return checked(r, p.rules.container)
		case "/networks/create":
			return checked(r, network)
		case "/networks/bridge/connect":
			return checked(r, connect)
		}
	}
	return errors.New("this call is not one its caller makes")
}

// What paper does to one container, by method and the path's last segment ("" for the container itself).
var containerCalls = map[string]map[string]bool{
	http.MethodGet:    {"json": true, "logs": true, "stats": true},
	http.MethodHead:   {"json": true, "logs": true, "stats": true},
	http.MethodPost:   {"attach": true, "wait": true, "stop": true, "kill": true, "start": true},
	http.MethodDelete: {"": true},
}

// route is the path without its API version. The engine decodes a path too, so one it could read
// differently from this check is refused.
func route(u *url.URL) (string, error) {
	if u.RawPath != "" || strings.Contains(u.Path, "//") {
		return "", errors.New("the path is encoded or has an empty segment")
	}
	for _, segment := range strings.Split(u.Path, "/") {
		if segment == "." || segment == ".." {
			return "", errors.New("the path has a relative segment")
		}
	}
	if found := version.FindString(u.Path); found != "" {
		return "/" + strings.TrimPrefix(u.Path, strings.TrimSuffix(found, "/")+"/"), nil
	}
	return u.Path, nil
}

// checked reads a JSON body, has it checked and forwards the result. Forwarding one encoding of the checked
// fields, rather than the bytes that arrived, leaves the engine's decoder nothing else to read: it also takes
// "readonlyrootfs" for ReadonlyRootfs.
func checked(r *http.Request, check func(object) (object, error)) error {
	if r.Header.Get("Content-Encoding") != "" {
		return errors.New("the body is encoded")
	}
	body, err := io.ReadAll(io.LimitReader(r.Body, maxBody+1))
	if err != nil {
		return fmt.Errorf("cannot read the body: %w", err)
	}
	if len(body) > maxBody {
		return errors.New("the body is too long")
	}
	decoder := json.NewDecoder(bytes.NewReader(body))
	decoder.UseNumber()
	var value object
	if err := decoder.Decode(&value); err != nil {
		return fmt.Errorf("the body is not a JSON object: %w", err)
	}
	if decoder.More() {
		return errors.New("the body holds more than one value")
	}
	kept, err := check(value)
	if err != nil {
		return err
	}
	if body, err = json.Marshal(kept); err != nil {
		return err
	}
	r.Body, r.ContentLength, r.TransferEncoding = io.NopCloser(bytes.NewReader(body)), int64(len(body)), nil
	r.Header.Del("Content-Length")
	return nil
}

// keep returns the named fields of `value`. Any other field must be empty; it is left out, which is the
// engine's default.
func keep(value object, allowed map[string]bool, where string) (object, error) {
	kept := object{}
	for key, field := range value {
		if allowed[key] {
			kept[key] = field
		} else if !empty(field) {
			return nil, fmt.Errorf("%s%s is set", where, key)
		}
	}
	return kept, nil
}

func empty(value any) bool {
	switch v := value.(type) {
	case nil:
		return true
	case bool:
		return !v
	case string:
		return v == ""
	case json.Number:
		number, err := strconv.ParseFloat(v.String(), 64)
		return err == nil && number == 0
	case []any:
		return !slices.ContainsFunc(v, func(item any) bool { return !empty(item) })
	case object:
		for _, item := range v {
			if !empty(item) {
				return false
			}
		}
		return true
	}
	return false
}

// container checks a create against what runtime/container.py builds: the pinned runtime image, a read-only
// root, every capability dropped, no privilege escalation, a process and a memory limit, the deployment's own user, no
// network or a paper run's own, and bind mounts under the roots with only /reports writable. What runs inside
// is not checked: the runtime image runs what it is told, and this decides only what that can reach.
func (c rules) container(value object) (object, error) {
	kept, err := keep(value, containerFields, "")
	if err != nil {
		return nil, err
	}
	if name, _ := kept["Image"].(string); !c.image.MatchString(name) {
		return nil, fmt.Errorf("image %q is not %s pinned by digest", name, c.repository)
	}
	if user, _ := kept["User"].(string); user != c.user {
		return nil, fmt.Errorf("user %q is not %s", user, c.user)
	}
	given, ok := kept["HostConfig"].(object)
	if !ok {
		return nil, errors.New("HostConfig is missing")
	}
	host, err := keep(given, hostFields, "HostConfig.")
	if err != nil {
		return nil, err
	}
	kept["HostConfig"] = host
	if host["ReadonlyRootfs"] != true {
		return nil, errors.New("the root filesystem is not read-only")
	}
	if !only(host["CapDrop"], "ALL") {
		return nil, errors.New("CapDrop is not exactly ALL")
	}
	if !only(host["SecurityOpt"], "no-new-privileges") {
		return nil, errors.New("SecurityOpt is not exactly no-new-privileges")
	}
	if limit, ok := host["PidsLimit"].(json.Number); !ok || strings.HasPrefix(limit.String(), "-") || empty(limit) {
		return nil, errors.New("there is no process limit")
	}
	if limit, ok := host["Memory"].(json.Number); !ok || strings.HasPrefix(limit.String(), "-") || empty(limit) {
		return nil, errors.New("there is no memory limit")
	}
	if mode, _ := host["NetworkMode"].(string); mode != "none" && (c.research || !paperNet.MatchString(mode)) {
		return nil, fmt.Errorf("network %q is neither none nor a paper run's", mode)
	}
	// Without a swap limit equal to the memory limit, the engine lets the container swap as much again.
	if swap, _ := host["MemorySwap"].(json.Number); swap != host["Memory"] {
		return nil, errors.New("the swap limit is not the memory limit")
	}
	// The engine decodes a field's name in any case: an object holding fields is forwarded as checked, like the body.
	if host["RestartPolicy"], err = sub(host["RestartPolicy"], restartFields, "RestartPolicy."); err != nil {
		return nil, err
	}
	if policy, _ := host["RestartPolicy"].(object); policy != nil && policy["Name"] != "no" && !empty(policy) {
		return nil, errors.New("a restart policy is set")
	}
	if tmpfs, _ := host["Tmpfs"].(object); len(tmpfs) > 1 || (len(tmpfs) == 1 && tmpfs["/tmp"] == nil) {
		return nil, errors.New("a tmpfs other than /tmp is set")
	} else if options, ok := tmpfs["/tmp"]; ok && !tmp(options) {
		return nil, errors.New("/tmp is not nosuid, noexec and of a bounded size")
	}
	if host["LogConfig"], err = sub(host["LogConfig"], logFields, "LogConfig."); err != nil {
		return nil, err
	}
	if err := logging(host["LogConfig"]); err != nil {
		return nil, err
	}
	mounts, _ := host["Mounts"].([]any)
	if host["Mounts"] != nil && mounts == nil {
		return nil, errors.New("Mounts is not a list")
	}
	for i, item := range mounts {
		given, _ := item.(object)
		mount, err := keep(given, mountFields, "a mount's ")
		if err != nil {
			return nil, err
		}
		mounts[i] = mount
		kind, _ := mount["Type"].(string)
		source, _ := mount["Source"].(string)
		target, _ := mount["Target"].(string)
		readOnly, _ := mount["ReadOnly"].(bool)
		if err := c.mount(kind, source, target, readOnly); err != nil {
			return nil, err
		}
	}
	return kept, nil
}

// sub is the checked fields of an object field, or what it was when that is not an object.
func sub(value any, allowed map[string]bool, where string) (any, error) {
	if given, ok := value.(object); ok {
		return keep(given, allowed, where)
	}
	return value, nil
}

func tmp(value any) bool {
	options, _ := value.(string)
	set := strings.Split(options, ",")
	for _, option := range set {
		if !tmpOptions[option] && !tmpSize.MatchString(option) {
			return false
		}
	}
	return slices.Contains(set, "nosuid") && slices.Contains(set, "noexec") &&
		slices.ContainsFunc(set, tmpSize.MatchString)
}

// named allows a create only under a name the proxy lets paper act on later: any other would take a name paper or
// Live uses.
func (c rules) named(query url.Values) error {
	for key, values := range query {
		if key != "name" && key != "platform" || len(values) != 1 {
			return fmt.Errorf("create option %q is set", key)
		}
	}
	if name := query.Get("name"); !c.names.MatchString(name) {
		return fmt.Errorf("container name %q is not one its caller names", name)
	}
	return nil
}

func only(value any, want string) bool {
	items, _ := value.([]any)
	return len(items) == 1 && items[0] == want
}

func logging(value any) error {
	config, _ := value.(object)
	if config == nil && value != nil {
		return errors.New("LogConfig is not an object")
	}
	if kind, _ := config["Type"].(string); kind != "" && kind != "json-file" {
		return fmt.Errorf("log driver %q is not json-file", kind)
	}
	options, _ := config["Config"].(object)
	for key := range options {
		if key != "max-size" && key != "max-file" {
			return fmt.Errorf("log option %q is set", key)
		}
	}
	return nil
}

// mount checks one bind mount. The source is checked as named and with its symlinks resolved, on the
// directories this container sees at their own paths: mounted by the engine, a symlink under a root reaches
// wherever it points.
func (c rules) mount(kind, source, target string, readOnly bool) error {
	if kind != "bind" {
		return fmt.Errorf("mount %s: type %q is not bind", source, kind)
	}
	if !readOnly && target != reports {
		return fmt.Errorf("mount %s: only %s may be writable, not %q", source, reports, target)
	}
	if !path.IsAbs(target) || path.Clean(target) != target || target == "/" {
		return fmt.Errorf("mount target %q is not a clean absolute path below /", target)
	}
	for _, system := range []string{"/proc", "/sys", "/dev"} {
		if under(target, system) {
			return fmt.Errorf("mount target %q lies in %s", target, system)
		}
	}
	if !path.IsAbs(source) || path.Clean(source) != source {
		return fmt.Errorf("mount source %q is not a clean absolute path", source)
	}
	resolved, err := filepath.EvalSymlinks(source)
	if err != nil {
		return fmt.Errorf("mount source %q cannot be resolved: %w", source, err)
	}
	for _, root := range c.roots {
		real, err := filepath.EvalSymlinks(root)
		if err == nil && under(source, root) && under(resolved, real) {
			return nil
		}
	}
	return fmt.Errorf("mount source %q (%q) lies outside %s", source, resolved, strings.Join(c.roots, ", "))
}

func under(value, directory string) bool {
	return value == directory || strings.HasPrefix(value, directory+"/")
}

// pull allows the runtime repository by tag or digest, and nothing else the same endpoint can do: fromSrc
// imports an image from the request's body.
// The engine reads the options from a form body before the query, so a pull has none.
func (c rules) pull(r *http.Request) error {
	if body, err := io.ReadAll(io.LimitReader(r.Body, 1)); err != nil || len(body) != 0 {
		return errors.New("a pull has a body")
	}
	r.Body, r.ContentLength = http.NoBody, 0
	r.Header.Del("Content-Type")
	query := r.URL.Query()
	for key, values := range query {
		if key != "fromImage" && key != "tag" && key != "platform" || len(values) != 1 {
			return fmt.Errorf("pull option %q is set", key)
		}
	}
	if query.Get("fromImage") != c.repository {
		return fmt.Errorf("image %q is not %s", query.Get("fromImage"), c.repository)
	}
	if !pullableTag.MatchString(query.Get("tag")) {
		return fmt.Errorf("tag %q is not a tag or a digest", query.Get("tag"))
	}
	return nil
}

// network checks a create against paper/runs.py: a bridge of a paper run's name with no route out.
func network(value object) (object, error) {
	kept, err := keep(value, networkFields, "")
	if err != nil {
		return nil, err
	}
	if name, _ := kept["Name"].(string); !paperNet.MatchString(name) {
		return nil, fmt.Errorf("network name %q is not a paper run's", name)
	}
	if kept["Driver"] != "bridge" {
		return nil, errors.New("the network driver is not bridge")
	}
	if kept["Internal"] != true {
		return nil, errors.New("the network is not internal")
	}
	if kept["IPAM"], err = sub(kept["IPAM"], ipamFields, "IPAM."); err != nil {
		return nil, err
	}
	if ipam, _ := kept["IPAM"].(object); ipam != nil {
		if driver := ipam["Driver"]; driver != "default" && !empty(driver) {
			return nil, errors.New("the IPAM driver is not default")
		}
	}
	return kept, nil
}

// connect allows only what paper/runs.py does with bridge: attach a paper run's egress proxy, with no endpoint
// settings, so no other container leaves its run's internal network.
func connect(value object) (object, error) {
	kept, err := keep(value, connectFields, "")
	if err != nil {
		return nil, err
	}
	name, _ := kept["Container"].(string)
	if !egress.MatchString(name) {
		return nil, fmt.Errorf("container %q is not a paper run's egress proxy", name)
	}
	if !empty(kept["EndpointConfig"]) {
		return nil, errors.New("endpoint settings are set")
	}
	return object{"Container": name}, nil
}
