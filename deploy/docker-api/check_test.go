package main

import (
	"bufio"
	"encoding/json"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const pinned = "ghcr.io/qoeop/trade-runtime@sha256:40dedf763163e20538fefe884ac18d06376db4306de43bd8aabaf9812155bfaa"

// What docker 29.1.3 sends for `docker run` of runtime/container.py's paper_command (recorded).
const recorded = `{"Hostname":"","Domainname":"","User":"501:20","AttachStdin":false,"AttachStdout":false,"AttachStderr":false,"Tty":false,"OpenStdin":false,"StdinOnce":false,"Env":["PYTHONDONTWRITEBYTECODE=1"],"Cmd":["-m","engine.egress","--port","3128"],"Image":"` + pinned + `","Volumes":{},"WorkingDir":"","Entrypoint":["python"],"Labels":{"trade.paper.role":"egress"},"StopTimeout":30,"HostConfig":{"Binds":null,"ContainerIDFile":"","LogConfig":{"Type":"json-file","Config":{"max-file":"3","max-size":"10m"}},"NetworkMode":"trade-paper-probe","PortBindings":{},"RestartPolicy":{"Name":"no","MaximumRetryCount":0},"AutoRemove":false,"VolumeDriver":"","VolumesFrom":null,"ConsoleSize":[0,0],"CapAdd":null,"CapDrop":["ALL"],"CgroupnsMode":"","Dns":null,"DnsOptions":[],"DnsSearch":[],"ExtraHosts":null,"GroupAdd":null,"IpcMode":"","Cgroup":"","Links":null,"OomScoreAdj":0,"PidMode":"","Privileged":false,"PublishAllPorts":false,"ReadonlyRootfs":true,"SecurityOpt":["no-new-privileges"],"Tmpfs":{"/tmp":"rw,nosuid,noexec,size=1073741824"},"UTSMode":"","UsernsMode":"","ShmSize":0,"Isolation":"","CpuShares":0,"Memory":268435456,"NanoCpus":0,"CgroupParent":"","BlkioWeight":0,"BlkioWeightDevice":[],"BlkioDeviceReadBps":[],"BlkioDeviceWriteBps":[],"BlkioDeviceReadIOps":[],"BlkioDeviceWriteIOps":[],"CpuPeriod":0,"CpuQuota":0,"CpuRealtimePeriod":0,"CpuRealtimeRuntime":0,"CpusetCpus":"","CpusetMems":"","Devices":[],"DeviceCgroupRules":null,"DeviceRequests":null,"MemoryReservation":0,"MemorySwap":268435456,"MemorySwappiness":-1,"OomKillDisable":false,"PidsLimit":256,"Ulimits":[],"CpuCount":0,"CpuPercent":0,"IOMaximumIOps":0,"IOMaximumBandwidth":0,"Mounts":MOUNTS,"MaskedPaths":null,"ReadonlyPaths":null},"NetworkingConfig":{"EndpointsConfig":{}}}`

const recordedNetwork = `{"Name":"trade-paper-probe","Driver":"bridge","Scope":"","IPAM":{"Driver":"default","Options":{},"Config":[]},"Internal":true,"Attachable":false,"Ingress":false,"ConfigOnly":false,"ConfigFrom":null,"Options":{},"Labels":{"trade.paper.id":"0"}}`

// engine is a stand-in for the Docker engine on a Unix socket: it records what reaches it.
type engine struct {
	calls   []string
	bodies  []string
	mounts  string // the Mounts of an inspection
	name    string // the Name of an inspection
	socket  string
	release func()
}

func newEngine(t *testing.T) *engine {
	t.Helper()
	dir, err := os.MkdirTemp("/tmp", "docker-api-") // a socket path has a short limit
	if err != nil {
		t.Fatal(err)
	}
	found := &engine{socket: filepath.Join(dir, "engine.sock"), mounts: "[]", name: "/trade-paper-1-runner"}
	listener, err := net.Listen("unix", found.socket)
	if err != nil {
		t.Fatal(err)
	}
	server := &http.Server{Handler: found}
	go server.Serve(listener)
	t.Cleanup(func() { server.Close(); os.RemoveAll(dir) })
	return found
}

func (e *engine) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if strings.HasSuffix(r.URL.Path, "/attach") {
		e.attach(w, r)
		return
	}
	if strings.HasSuffix(r.URL.Path, "/json") && strings.Contains(r.URL.Path, "gone/") {
		w.WriteHeader(http.StatusNotFound)
		return
	}
	if strings.HasSuffix(r.URL.Path, "/json") && strings.HasPrefix(r.URL.Path, "/containers/") {
		_, _ = io.WriteString(w, `{"Name":"`+e.name+`","Mounts":`+e.mounts+`}`)
		return
	}
	body, _ := io.ReadAll(r.Body)
	e.calls = append(e.calls, r.Method+" "+r.URL.Path)
	e.bodies = append(e.bodies, string(body))
}

// attach answers as the engine does: 101, then a raw stream both ways.
func (e *engine) attach(w http.ResponseWriter, r *http.Request) {
	conn, buffered, err := w.(http.Hijacker).Hijack()
	if err != nil {
		return
	}
	defer conn.Close()
	_, _ = io.WriteString(conn, "HTTP/1.1 101 UPGRADED\r\nConnection: Upgrade\r\nUpgrade: tcp\r\n\r\n")
	line, _ := buffered.ReadString('\n')
	_, _ = io.WriteString(conn, "echo "+line)
}

func newTestProxy(t *testing.T, roots ...string) (*engine, *httptest.Server, string) {
	t.Helper()
	return newProxyOf(t, false, roots...)
}

// newResearchProxy is the MCP service's instance (--research).
func newResearchProxy(t *testing.T) (*engine, *httptest.Server, string) {
	t.Helper()
	return newProxyOf(t, true)
}

func newProxyOf(t *testing.T, research bool, roots ...string) (*engine, *httptest.Server, string) {
	t.Helper()
	root, err := filepath.EvalSymlinks(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(filepath.Join(root, "out"), 0o755); err != nil {
		t.Fatal(err)
	}
	found, err := newRules("ghcr.io/qoeop/trade-runtime", "501:20", append([]string{root}, roots...), research)
	if err != nil {
		t.Fatal(err)
	}
	fake := newEngine(t)
	server := httptest.NewServer(newProxy(fake.socket, found))
	t.Cleanup(server.Close)
	return fake, server, root
}

func call(t *testing.T, server *httptest.Server, method, target, body string) (int, string) {
	t.Helper()
	request, err := http.NewRequest(method, server.URL+target, strings.NewReader(body))
	if err != nil {
		t.Fatal(err)
	}
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		t.Fatal(err)
	}
	defer response.Body.Close()
	text, _ := io.ReadAll(response.Body)
	return response.StatusCode, string(text)
}

func create(root string) string {
	return strings.Replace(recorded, "MOUNTS", `[{"Type":"bind","Source":"`+root+`/out","Target":"/reports"}]`, 1)
}

func TestCreateAsRecordedPassesAndForwardsOnlyWhatWasChecked(t *testing.T) {
	fake, server, root := newTestProxy(t)
	if code, text := call(t, server, "POST", "/v1.52/containers/create?name=trade-paper-x&platform=linux%2Famd64", create(root)); code != 200 {
		t.Fatalf("refused the recorded create: %d %s", code, text)
	}
	var forwarded object
	if err := json.Unmarshal([]byte(fake.bodies[0]), &forwarded); err != nil {
		t.Fatal(err)
	}
	host := forwarded["HostConfig"].(object)
	if forwarded["Image"] != pinned || host["ReadonlyRootfs"] != true || len(host["Mounts"].([]any)) != 1 {
		t.Fatalf("the forwarded create lost a checked field: %s", fake.bodies[0])
	}
	if _, found := host["Privileged"]; found {
		t.Fatalf("an unchecked field was forwarded: %s", fake.bodies[0])
	}
}

// A paper runner is created with a `--cpus` limit (paper/runs.py RUNNER_CPUS), which docker sends as NanoCpus.
func TestCreateWithACpuLimitPassesAndForwardsIt(t *testing.T) {
	fake, server, root := newTestProxy(t)
	body := strings.Replace(create(root), `"NanoCpus":0`, `"NanoCpus":500000000`, 1)
	if code, text := call(t, server, "POST", "/containers/create?name=trade-paper-x", body); code != 200 {
		t.Fatalf("refused a create with a cpu limit: %d %s", code, text)
	}
	if !strings.Contains(fake.bodies[0], `"NanoCpus":500000000`) {
		t.Fatalf("the cpu limit was not forwarded: %s", fake.bodies[0])
	}
}

func TestCreateRefusals(t *testing.T) {
	_, _, root := newTestProxy(t)
	outside := t.TempDir()
	if err := os.Symlink("/", filepath.Join(root, "escape")); err != nil {
		t.Fatal(err)
	}
	mounts := func(mount string) [2]string {
		return [2]string{`"Source":"` + root + `/out","Target":"/reports"`, mount}
	}
	cases := map[string][2]string{
		"privileged":         {`"Privileged":false`, `"Privileged":true`},
		"lowercase field":    {`"Privileged":false`, `"privileged":true`},
		"cap add":            {`"CapAdd":null`, `"CapAdd":["SYS_ADMIN"]`},
		"caps kept":          {`"CapDrop":["ALL"]`, `"CapDrop":["NET_RAW"]`},
		"binds":              {`"Binds":null`, `"Binds":["/:/host"]`},
		"volumes from":       {`"VolumesFrom":null`, `"VolumesFrom":["trade-ide-ledger-1"]`},
		"devices":            {`"Devices":[]`, `"Devices":[{"PathOnHost":"/dev/sda"}]`},
		"pid host":           {`"PidMode":""`, `"PidMode":"host"`},
		"ipc host":           {`"IpcMode":""`, `"IpcMode":"host"`},
		"uts host":           {`"UTSMode":""`, `"UTSMode":"host"`},
		"userns host":        {`"UsernsMode":""`, `"UsernsMode":"host"`},
		"cgroup parent":      {`"CgroupParent":""`, `"CgroupParent":"/"`},
		"ports":              {`"PortBindings":{}`, `"PortBindings":{"80/tcp":[{"HostPort":"80"}]}`},
		"network host":       {`"NetworkMode":"trade-paper-probe"`, `"NetworkMode":"host"`},
		"network bridge":     {`"NetworkMode":"trade-paper-probe"`, `"NetworkMode":"bridge"`},
		"network of another": {`"NetworkMode":"trade-paper-probe"`, `"NetworkMode":"container:trade-ide-ledger-1"`},
		"writable root":      {`"ReadonlyRootfs":true`, `"ReadonlyRootfs":false`},
		"both spellings":     {`"ReadonlyRootfs":true`, `"ReadonlyRootfs":false,"readonlyrootfs":true`},
		"seccomp off":        {`"SecurityOpt":["no-new-privileges"]`, `"SecurityOpt":["seccomp=unconfined"]`},
		"no process limit":   {`"PidsLimit":256`, `"PidsLimit":-1`},
		// Memory and MemorySwap alike, as the swap rule refuses any other pair by itself.
		"no memory limit":    {`268435456`, `0`},
		"negative memory":    {`268435456`, `-1`},
		"zero process limit": {`"PidsLimit":256`, `"PidsLimit":0`},
		"restart":            {`"Name":"no"`, `"Name":"always"`},
		"log driver":         {`"Type":"json-file"`, `"Type":"syslog"`},
		"other tmpfs":        {`"Tmpfs":{"/tmp"`, `"Tmpfs":{"/etc"`},
		"tmp exec":           {`rw,nosuid,noexec,size=1073741824`, `rw,exec,suid,dev`},
		"tmp unbounded":      {`rw,nosuid,noexec,size=1073741824`, `rw,nosuid,noexec`},
		"tmp both ways":      {`rw,nosuid,noexec,size=1073741824`, `rw,nosuid,noexec,size=1073741824,exec`},
		"unlimited swap":     {`"MemorySwap":268435456`, `"MemorySwap":-1`},
		"no swap limit":      {`"MemorySwap":268435456`, `"MemorySwap":0`},
		"restart by case":    {`"Name":"no"`, `"Name":"no","name":"always"`},
		"log driver by case": {`"Type":"json-file"`, `"type":"syslog"`},
		"log beside by case": {`"Type":"json-file"`, `"Type":"json-file","type":"syslog"`},
		"root user":          {`"User":"501:20"`, `"User":"0:0"`},
		"named user":         {`"User":"501:20"`, `"User":"root"`},
		"another user":       {`"User":"501:20"`, `"User":"1000:1000"`},
		"other image":        {pinned, "alpine@sha256:40dedf763163e20538fefe884ac18d06376db4306de43bd8aabaf9812155bfaa"},
		"tag, no digest":     {pinned, "ghcr.io/qoeop/trade-runtime:main"},
		"anonymous volume":   {`"Volumes":{}`, `"Volumes":{"/data":{"x":1}}`},
		"endpoint config":    {`"EndpointsConfig":{}`, `"EndpointsConfig":{"trade-ide_default":{"x":1}}`},
		"mount of /":         mounts(`"Source":"/","Target":"/reports"`),
		"mount outside":      mounts(`"Source":"` + outside + `","Target":"/reports"`),
		"mount through ..":   mounts(`"Source":"` + root + `/../..","Target":"/reports"`),
		"mount by symlink":   mounts(`"Source":"` + root + `/escape","Target":"/reports"`),
		"mount missing":      mounts(`"Source":"` + root + `/missing","Target":"/reports"`),
		"writable elsewhere": mounts(`"Source":"` + root + `/out","Target":"/inputs"`),
		"mount at /proc":     mounts(`"Source":"` + root + `/out","Target":"/proc/x","ReadOnly":true`),
		"mount at /sys":      mounts(`"Source":"` + root + `/out","Target":"/sys/x","ReadOnly":true`),
		"mount at /dev":      mounts(`"Source":"` + root + `/out","Target":"/dev","ReadOnly":true`),
		"mount at /":         mounts(`"Source":"` + root + `/out","Target":"/","ReadOnly":true`),
		"not a bind":         {`"Type":"bind"`, `"Type":"volume"`},
		"mount options":      mounts(`"Source":"` + root + `/out","Target":"/reports","BindOptions":{"Propagation":"rshared"}`),
	}
	for name, change := range cases {
		t.Run(name, func(t *testing.T) {
			fake, server, root2 := newTestProxy(t, root)
			body := create(root2)
			body = strings.Replace(body, root2+"/out", root+"/out", 1)
			if !strings.Contains(body, change[0]) {
				t.Fatalf("the recorded create has no %s", change[0])
			}
			code, text := call(t, server, "POST", "/containers/create?name=trade-paper-x", strings.ReplaceAll(body, change[0], change[1]))
			if code != 403 || !strings.Contains(text, "DOCKER_API_REFUSED") {
				t.Fatalf("not refused: %d %s", code, text)
			}
			if len(fake.calls) != 0 {
				t.Fatalf("a refused call reached the engine: %v", fake.calls)
			}
		})
	}
}

func TestCreateRefusesWhatCannotBeRead(t *testing.T) {
	_, server, _ := newTestProxy(t)
	for name, body := range map[string]string{"empty": "", "text": "x", "list": "[]", "two values": "{} {}",
		"no host config": `{"Image":"` + pinned + `","User":"501:20"}`} {
		if code, _ := call(t, server, "POST", "/containers/create?name=trade-paper-x", body); code != 403 {
			t.Errorf("%s: not refused: %d", name, code)
		}
	}
	long := `{"Labels":{"x":"` + strings.Repeat("x", maxBody) + `"}}`
	if code, _ := call(t, server, "POST", "/containers/create?name=trade-paper-x", long); code != 403 {
		t.Errorf("a long body was not refused: %d", code)
	}
}

func TestOnlyTheDaemonsCallsPass(t *testing.T) {
	allowed := [][2]string{
		{"HEAD", "/_ping"}, {"GET", "/_ping"}, {"GET", "/v1.52/version"}, {"GET", "/v1.52/containers/json?all=1"},
		{"GET", "/v1.52/containers/trade-paper-1-runner/json"}, {"GET", "/containers/abc/logs?tail=20"},
		{"GET", "/v1.52/containers/trade-paper-1-runner/stats?stream=0&one-shot=1"},
		{"POST", "/v1.52/containers/abc/wait?condition=removed"}, {"POST", "/containers/abc/stop?t=1"},
		{"POST", "/containers/abc/kill"}, {"DELETE", "/v1.52/containers/abc?force=1"},
		{"GET", "/v1.52/networks/trade-paper-1"}, {"DELETE", "/networks/trade-paper-1"},
		{"GET", "/v1.52/containers/trade-live-0123456789ab-run1-runner/json"},
		{"GET", "/v1.52/containers/trade-live-0123456789ab-run1-runner/stats?stream=0"},
		{"GET", "/v1.52/images/" + pinned + "/json"},
		{"POST", "/v1.52/images/create?fromImage=ghcr.io%2Fqoeop%2Ftrade-runtime&tag=main"},
	}
	for _, item := range allowed {
		_, server, _ := newTestProxy(t)
		if code, text := call(t, server, item[0], item[1], ""); code != 200 {
			t.Errorf("%v refused: %d %s", item, code, text)
		}
	}
	refused := [][2]string{
		{"POST", "/v1.52/containers/abc/exec"}, {"POST", "/exec/abc/start"}, {"POST", "/containers/abc/update"},
		{"PUT", "/containers/abc/archive"}, {"GET", "/containers/abc/archive"}, {"POST", "/containers/abc/commit"},
		{"POST", "/containers/abc/stats"},
		{"POST", "/volumes/create"}, {"GET", "/volumes"}, {"POST", "/build"}, {"POST", "/commit"},
		{"GET", "/secrets"}, {"POST", "/swarm/init"}, {"POST", "/plugins/pull"}, {"POST", "/system/prune"},
		{"POST", "/images/abc/push"}, {"POST", "/images/abc/tag"}, {"DELETE", "/images/abc"},
		{"POST", "/networks/trade-ide_default/connect"}, {"PUT", "/containers/abc/json"},
		{"POST", "/images/create?fromSrc=-&repo=ghcr.io/qoeop/trade-runtime&tag=main"},
		{"POST", "/images/create?fromImage=ghcr.io/qoeop/trade-runtime&fromSrc=-&tag=main"},
		{"POST", "/images/create?fromImage=alpine&tag=latest"},
		{"GET", "/containers/trade-ide-ledger-1/json"}, {"GET", "/containers/trade-live-k-1-runner/logs"},
		{"POST", "/containers/trade-live-k-1-runner/stop"}, {"DELETE", "/containers/trade-live-k-1-runner"},
		{"POST", "/containers/docker-api/stop"}, {"DELETE", "/containers/trade-ide-ide-1"},
		{"GET", "/networks/trade-ide_default"}, {"DELETE", "/networks/bridge"},
		{"POST", "/images/create?fromImage=ghcr.io/qoeop/trade-runtime"},
		{"GET", "/images/../secrets/abc/json"}, {"POST", "/containers/x%2Fexec/stop"},
		{"POST", "/containers//stop"}, {"POST", "/v1.52/containers/../exec/stop"},
	}
	for _, item := range refused {
		fake, server, _ := newTestProxy(t)
		target, err := url.Parse(server.URL + item[1])
		if err != nil {
			t.Fatal(err)
		}
		request := &http.Request{Method: item[0], URL: target, Header: http.Header{}, Host: target.Host}
		response, err := http.DefaultTransport.RoundTrip(request)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if response.StatusCode != 403 || len(fake.calls) != 0 {
			t.Errorf("%v not refused: %d, engine saw %v", item, response.StatusCode, fake.calls)
		}
	}
}

func TestNetworkCreate(t *testing.T) {
	fake, server, _ := newTestProxy(t)
	if code, text := call(t, server, "POST", "/v1.52/networks/create", recordedNetwork); code != 200 {
		t.Fatalf("refused the recorded network: %d %s", code, text)
	}
	if !strings.Contains(fake.bodies[0], `"Internal":true`) || strings.Contains(fake.bodies[0], "ConfigFrom") {
		t.Fatalf("forwarded %s", fake.bodies[0])
	}
	for name, change := range map[string][2]string{
		"route out":    {`"Internal":true`, `"Internal":false`},
		"other name":   {`"Name":"trade-paper-probe"`, `"Name":"trade-ide_default"`},
		"other driver": {`"Driver":"bridge"`, `"Driver":"macvlan"`},
		"options":      {`"Options":{},"Labels"`, `"Options":{"com.docker.network.bridge.name":"x"},"Labels"`},
		"ipam driver":  {`"IPAM":{"Driver":"default"`, `"IPAM":{"Driver":"evil"`},
		"ipam config":  {`"Config":[]`, `"Config":[{"Subnet":"10.0.0.0/8"}]`},
	} {
		if !strings.Contains(recordedNetwork, change[0]) {
			t.Fatalf("the recorded network has no %s", change[0])
		}
		if code, _ := call(t, server, "POST", "/networks/create", strings.Replace(recordedNetwork, change[0], change[1], 1)); code != 403 {
			t.Errorf("%s: not refused: %d", name, code)
		}
	}
}

// A create that passes does not hold at start: the mount happens then, and the daemon can write under the roots.
func TestStartChecksTheMountsAgain(t *testing.T) {
	fake, server, root := newTestProxy(t)
	fake.mounts = `[{"Type":"bind","Source":"` + root + `/out","Destination":"/reports","RW":true}]`
	if code, text := call(t, server, "POST", "/containers/abc/start", ""); code != 200 {
		t.Fatalf("refused a good start: %d %s", code, text)
	}
	if err := os.Remove(root + "/out"); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink("/", root+"/out"); err != nil {
		t.Fatal(err)
	}
	if code, text := call(t, server, "POST", "/containers/abc/start", ""); code != 403 || !strings.Contains(text, "lies outside") {
		t.Fatalf("the swapped source was not refused: %d %s", code, text)
	}
	for name, mounts := range map[string]string{
		"a container mounting elsewhere": `[{"Type":"bind","Source":"/etc","Destination":"/x","RW":false}]`,
		"a named volume":                 `[{"Type":"volume","Source":"","Destination":"/x","RW":true}]`,
	} {
		fake.mounts = mounts
		if code, _ := call(t, server, "POST", "/containers/abc/start", ""); code != 403 {
			t.Errorf("%s: not refused: %d", name, code)
		}
	}
	if len(fake.calls) != 1 {
		t.Fatalf("a refused start reached the engine: %v", fake.calls)
	}
	if code, text := call(t, server, "POST", "/containers/trade-paper-gone/start", ""); code != 200 {
		t.Fatalf("a missing container is the engine's to answer: %d %s", code, text)
	}
}

func TestAttachStreamsBothWays(t *testing.T) {
	_, server, _ := newTestProxy(t)
	conn, err := net.Dial("tcp", strings.TrimPrefix(server.URL, "http://"))
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	_, _ = io.WriteString(conn, "POST /v1.52/containers/abc/attach?stream=1&stdout=1 HTTP/1.1\r\nHost: docker\r\nConnection: Upgrade\r\nUpgrade: tcp\r\n\r\n")
	reader := bufio.NewReader(conn)
	response, err := http.ReadResponse(reader, nil)
	if err != nil {
		t.Fatal(err)
	}
	if response.StatusCode != 101 {
		t.Fatalf("no upgrade: %s", response.Status)
	}
	_, _ = io.WriteString(conn, "hello\n")
	if line, err := reader.ReadString('\n'); err != nil || line != "echo hello\n" {
		t.Fatalf("the stream did not pass: %q %v", line, err)
	}
}

func TestRulesNeedTheirConfiguration(t *testing.T) {
	for name, roots := range map[string][]string{"none": nil, "relative": {"x"}, "root": {"/"}, "unclean": {"/a/../b"}} {
		if _, err := newRules("r", "501:20", roots, false); err == nil {
			t.Errorf("%s: accepted", name)
		}
	}
	if _, err := newRules("", "501:20", []string{"/a"}, false); err == nil {
		t.Error("no repository: accepted")
	}
	for _, user := range []string{"", "root", "0:0", "501"} {
		if _, err := newRules("r", user, []string{"/a"}, false); err == nil {
			t.Errorf("user %q: accepted", user)
		}
	}
}

// An ID is what `docker run` attaches, waits and starts by: its container is admitted only when paper names it.
func TestAnIDIsAdmittedOnlyForAContainerPaperNames(t *testing.T) {
	id := "/containers/0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
	for _, name := range []string{"/trade-paper-1-runner", "/trade-paper-compare-k-1-native", "/runtime-probe-1-2"} {
		fake, server, _ := newTestProxy(t)
		fake.name = name
		for _, item := range [][2]string{{"POST", id + "/wait"}, {"POST", id + "/start"}, {"DELETE", id}} {
			if code, text := call(t, server, item[0], item[1], ""); code != 200 {
				t.Errorf("%s %v refused: %d %s", name, item, code, text)
			}
		}
	}
	for _, name := range []string{"/trade-ide-ledger-1", "/trade-live-k-1-runner", "/docker-api", ""} {
		fake, server, _ := newTestProxy(t)
		fake.name = name
		for _, item := range [][2]string{{"GET", id + "/logs"}, {"POST", id + "/kill"}, {"POST", id + "/start"}, {"DELETE", id}} {
			if code, _ := call(t, server, item[0], item[1], ""); code != 403 {
				t.Errorf("%q %v not refused: %d", name, item, code)
			}
		}
		if len(fake.calls) != 0 {
			t.Errorf("%q: a refused call reached the engine: %v", name, fake.calls)
		}
	}
}

// What docker 29.1.3 sends for `docker network connect bridge NAME` (recorded).
const recordedConnect = `{"Container":"trade-paper-0123456789ab-7-egress","EndpointConfig":{"IPAMConfig":{"IPv4Address":"","IPv6Address":""},"Links":null,"Aliases":[],"DriverOpts":{},"GwPriority":0,"NetworkID":"","EndpointID":"","Gateway":"","IPAddress":"","MacAddress":"","IPPrefixLen":0,"IPv6Gateway":"","GlobalIPv6Address":"","GlobalIPv6PrefixLen":0,"DNSNames":null}}`

func TestBridgeTakesOnlyAPaperRunsEgress(t *testing.T) {
	fake, server, _ := newTestProxy(t)
	if code, text := call(t, server, "POST", "/v1.47/networks/bridge/connect", recordedConnect); code != 200 {
		t.Fatalf("refused the recorded connect: %d %s", code, text)
	}
	if fake.bodies[0] != `{"Container":"trade-paper-0123456789ab-7-egress"}` {
		t.Fatalf("forwarded %s", fake.bodies[0])
	}
	for name, change := range map[string][2]string{
		"a runner":        {"-7-egress", "-7-runner"},
		"another service": {"trade-paper-0123456789ab-7-egress", "trade-ide-ledger-1"},
		"an ID":           {"trade-paper-0123456789ab-7-egress", "0123456789ab"},
		"an alias":        {`"Aliases":[]`, `"Aliases":["ledger"]`},
		"a fixed address": {`"IPAddress":""`, `"IPAddress":"172.17.0.9"`},
		"another field":   {`"Container":`, `"Force":true,"Container":`},
		"no container":    {`"Container":"trade-paper-0123456789ab-7-egress",`, ``},
	} {
		if !strings.Contains(recordedConnect, change[0]) {
			t.Fatalf("the recorded connect has no %s", change[0])
		}
		if code, _ := call(t, server, "POST", "/networks/bridge/connect", strings.Replace(recordedConnect, change[0], change[1], 1)); code != 403 {
			t.Errorf("%s: not refused: %d", name, code)
		}
	}
	if code, _ := call(t, server, "POST", "/networks/bridge/connect", ""); code != 403 {
		t.Errorf("an empty body: not refused: %d", code)
	}
	if len(fake.calls) != 1 {
		t.Fatalf("a refused connect reached the engine: %v", fake.calls)
	}
}

// The engine decodes a mount's fields in any case: what is forwarded is what was checked.
func TestAMountIsForwardedAsChecked(t *testing.T) {
	fake, server, root := newTestProxy(t)
	body := strings.Replace(create(root), `"Target":"/reports"}]`, `"Target":"/inputs","ReadOnly":true,"readonly":false}]`, 1)
	if code, text := call(t, server, "POST", "/containers/create?name=trade-paper-x", body); code != 200 {
		t.Fatalf("refused: %d %s", code, text)
	}
	if strings.Contains(fake.bodies[0], `"readonly"`) || !strings.Contains(fake.bodies[0], `"ReadOnly":true`) {
		t.Fatalf("the mount was not forwarded as checked: %s", fake.bodies[0])
	}
}

func TestACreateNamesAContainerPaperOwns(t *testing.T) {
	for _, query := range []string{"", "?name=trade-live-0123456789ab-run1-runner", "?name=trade-ide-ide-1",
		"?name=trade-paper-x&name=trade-live-x", "?name=trade-paper-x&pull=always"} {
		fake, server, root := newTestProxy(t)
		if code, _ := call(t, server, "POST", "/containers/create"+query, create(root)); code != 403 || len(fake.calls) != 0 {
			t.Errorf("%q: not refused: %d", query, code)
		}
	}
}

// The engine reads a pull's options from a form body before its query.
func TestAPullHasNoBody(t *testing.T) {
	for _, body := range []string{"fromImage=&fromSrc=http://192.0.2.1/x.tar&repo=ghcr.io/qoeop/trade-runtime&tag=x",
		"fromImage=alpine&tag=latest"} {
		fake, server, _ := newTestProxy(t)
		request, err := http.NewRequest("POST", server.URL+"/v1.52/images/create?fromImage=ghcr.io/qoeop/trade-runtime&tag=main",
			strings.NewReader(body))
		if err != nil {
			t.Fatal(err)
		}
		request.Header.Set("Content-Type", "application/x-www-form-urlencoded")
		response, err := http.DefaultClient.Do(request)
		if err != nil {
			t.Fatal(err)
		}
		response.Body.Close()
		if response.StatusCode != 403 || len(fake.calls) != 0 {
			t.Errorf("%q: not refused: %d", body, response.StatusCode)
		}
	}
	fake, server, _ := newTestProxy(t)
	if code, _ := call(t, server, "POST", "/images/create?fromImage=ghcr.io/qoeop/trade-runtime&tag=main&tag=x", ""); code != 403 ||
		len(fake.calls) != 0 {
		t.Errorf("a repeated option was not refused: %d", code)
	}
}

func TestANetworksIPAMIsForwardedAsChecked(t *testing.T) {
	fake, server, _ := newTestProxy(t)
	if code, text := call(t, server, "POST", "/networks/create", recordedNetwork); code != 200 {
		t.Fatalf("refused: %d %s", code, text)
	}
	if strings.Contains(fake.bodies[0], `"Options":{},"Config"`) || strings.Contains(fake.bodies[0], `"Config":[]`) {
		t.Fatalf("IPAM was not forwarded as checked: %s", fake.bodies[0])
	}
}

// A replay's stage as runtime/container.py builds it: no network, the stage's own name (replay/entry.py).
func researchCreate(root string) string {
	return strings.Replace(create(root), `"NetworkMode":"trade-paper-probe"`, `"NetworkMode":"none"`, 1)
}

func TestTheResearchInstanceAdmitsReplaysOnly(t *testing.T) {
	allowed := [][2]string{
		{"GET", "/v1.52/info"}, {"HEAD", "/_ping"}, {"GET", "/v1.52/containers/json?all=1"},
		{"GET", "/v1.52/containers/trade-ide-ledger-1/stats?stream=0&one-shot=1"},
		{"GET", "/v1.52/containers/replay-research-trial-12-native/json"},
		{"POST", "/v1.52/containers/replay-research-trial-12-native/stop?t=10"},
		{"POST", "/v1.52/containers/replay-research-trial-12-native/wait"},
		{"DELETE", "/v1.52/containers/runtime-probe-1-2?force=1"},
		{"POST", "/v1.52/images/create?fromImage=ghcr.io%2Fqoeop%2Ftrade-runtime&tag=main"},
	}
	for _, item := range allowed {
		_, server, _ := newResearchProxy(t)
		if code, text := call(t, server, item[0], item[1], ""); code != 200 {
			t.Errorf("%v refused: %d %s", item, code, text)
		}
	}
	refused := [][2]string{
		{"GET", "/v1.52/containers/trade-paper-1-runner/json"}, {"POST", "/containers/trade-paper-1-runner/stop"},
		{"DELETE", "/containers/trade-paper-1-runner"}, {"GET", "/containers/trade-live-k-1-runner/json"},
		{"GET", "/containers/trade-ide-ledger-1/logs"}, {"POST", "/containers/trade-ide-ledger-1/stop"},
		{"GET", "/v1.52/networks/trade-paper-1"}, {"DELETE", "/networks/trade-paper-1"},
		{"POST", "/networks/create"}, {"POST", "/networks/bridge/connect"}, {"POST", "/info"},
		{"GET", "/v1.52/networks"},
	}
	for _, item := range refused {
		fake, server, _ := newResearchProxy(t)
		if code, _ := call(t, server, item[0], item[1], ""); code != 403 || len(fake.calls) != 0 {
			t.Errorf("%v not refused: %d, engine saw %v", item, code, fake.calls)
		}
	}
}

func TestTheResearchInstanceCreatesAReplayStageWithoutANetwork(t *testing.T) {
	_, server, root := newResearchProxy(t)
	for _, name := range []string{"replay-research-trial-12-native", "runtime-probe-1-2"} {
		if code, text := call(t, server, "POST", "/containers/create?name="+name, researchCreate(root)); code != 200 {
			t.Fatalf("refused %s: %d %s", name, code, text)
		}
	}
	for _, item := range []struct {
		query, reason string
		body          func(string) string
	}{
		{"?name=replay-research-trial-12-native", "network", create}, // on a paper run's network
		{"?name=trade-paper-x", "name", researchCreate},
	} {
		fake, server, root := newResearchProxy(t)
		code, text := call(t, server, "POST", "/containers/create"+item.query, item.body(root))
		if code != 403 || len(fake.calls) != 0 || !strings.Contains(text, item.reason) {
			t.Errorf("%q: not refused for its %s: %d %s", item.query, item.reason, code, text)
		}
	}
}

func TestThePaperInstanceStaysAsItWas(t *testing.T) {
	for _, item := range [][2]string{
		{"GET", "/v1.52/info"}, {"GET", "/v1.52/containers/trade-ide-ledger-1/stats?stream=0"},
		{"POST", "/containers/replay-research-trial-12-native/stop"},
	} {
		fake, server, _ := newTestProxy(t)
		if code, _ := call(t, server, item[0], item[1], ""); code != 403 || len(fake.calls) != 0 {
			t.Errorf("%v not refused: %d, engine saw %v", item, code, fake.calls)
		}
	}
	fake, server, root := newTestProxy(t)
	if code, _ := call(t, server, "POST", "/containers/create?name=replay-research-trial-12-native",
		researchCreate(root)); code != 403 || len(fake.calls) != 0 {
		t.Errorf("paper's instance created a research replay's stage: %d", code)
	}
}

// An inputs volume (#5907): a replay's market export, filled by `docker cp` into a fill container that is never
// started, and mounted read-only by the stages. Every other volume, a writable one outside a fill container's
// /reports, another instance's volume and any other use of a fill container are refused.
func volumeOf(root string) string {
	return "trade-inputs-" + volumeOwner(root) + "-0123456789abcdef0123456789abcdef"
}

func withMounts(root, mounts string) string {
	return strings.Replace(researchCreate(root), `[{"Type":"bind","Source":"`+root+`/out","Target":"/reports"}]`, mounts, 1)
}

func stageWithVolume(root, volumeMount string) string {
	return withMounts(root, `[{"Type":"bind","Source":"`+root+`/out","Target":"/reports"},`+volumeMount+`]`)
}

func TestAnInputsVolumeIsMountedReadOnlyAndFilledOnlyThroughAFillContainer(t *testing.T) {
	_, server, root := newResearchProxy(t)
	volume := volumeOf(root)
	for name, item := range map[string][2]string{
		"a stage reads the volume":   {"replay-research-trial-12-native", stageWithVolume(root, `{"Type":"volume","Source":"`+volume+`","Target":"/inputs/market","ReadOnly":true}`)},
		"a fill container writes it": {"replay-research-trial-12-fill", withMounts(root, `[{"Type":"volume","Source":"`+volume+`","Target":"/reports"}]`)},
	} {
		if code, text := call(t, server, "POST", "/containers/create?name="+item[0], item[1]); code != 200 {
			t.Errorf("%s: refused: %d %s", name, code, text)
		}
	}
	for _, item := range [][2]string{
		{"HEAD", "/v1.52/containers/replay-research-trial-12-fill/archive?path=%2Freports"},
		{"PUT", "/v1.52/containers/replay-research-trial-12-fill/archive?noOverwriteDirNonDir=true&path=%2Freports"},
		{"DELETE", "/v1.52/volumes/" + volume},
	} {
		if code, text := call(t, server, item[0], item[1], ""); code != 200 {
			t.Errorf("%v refused: %d %s", item, code, text)
		}
	}
	_, paper, root := newTestProxy(t)
	volume = volumeOf(root)
	fill := strings.Replace(create(root), `[{"Type":"bind","Source":"`+root+`/out","Target":"/reports"}]`,
		`[{"Type":"volume","Source":"`+volume+`","Target":"/reports"}]`, 1)
	if code, text := call(t, paper, "POST", "/containers/create?name=trade-paper-x-fill", fill); code != 200 {
		t.Errorf("paper's instance refused its fill container: %d %s", code, text)
	}
}

func TestEveryOtherUseOfAVolumeOrAFillContainerIsRefused(t *testing.T) {
	_, _, root := newResearchProxy(t)
	volume, elsewhere := volumeOf(root), volumeOf("/elsewhere")
	read := `{"Type":"volume","Source":"` + volume + `","Target":"/inputs/market","ReadOnly":true}`
	creates := map[string][2]string{
		"another volume name":           {"replay-x-native", stageWithVolume(root, `{"Type":"volume","Source":"trade-ide_trade-ide-agent","Target":"/inputs/market","ReadOnly":true}`)},
		"another instance's volume":     {"replay-x-native", stageWithVolume(root, `{"Type":"volume","Source":"`+elsewhere+`","Target":"/inputs/market","ReadOnly":true}`)},
		"a fill of another instance's":  {"replay-x-fill", withMounts(root, `[{"Type":"volume","Source":"`+elsewhere+`","Target":"/reports"}]`)},
		"a malformed inputs volume":     {"replay-x-native", stageWithVolume(root, `{"Type":"volume","Source":"trade-inputs-x","Target":"/inputs/market","ReadOnly":true}`)},
		"an anonymous volume":           {"replay-x-native", stageWithVolume(root, `{"Type":"volume","Source":"","Target":"/inputs/market","ReadOnly":true}`)},
		"a writable volume in a stage":  {"replay-x-native", stageWithVolume(root, `{"Type":"volume","Source":"`+volume+`","Target":"/inputs/market"}`)},
		"a stage writing it at reports": {"replay-x-native", withMounts(root, `[{"Type":"volume","Source":"`+volume+`","Target":"/reports"}]`)},
		"volume options":                {"replay-x-native", stageWithVolume(root, `{"Type":"volume","Source":"`+volume+`","Target":"/inputs/market","ReadOnly":true,"VolumeOptions":{"DriverConfig":{"Name":"local","Options":{"type":"none","o":"bind","device":"/"}}}}`)},
		"a fill writing elsewhere":      {"replay-x-fill", withMounts(root, `[{"Type":"volume","Source":"`+volume+`","Target":"/inputs"}]`)},
		"a fill reading the volume":     {"replay-x-fill", withMounts(root, `[`+read+`]`)},
		"a fill with a bind":            {"replay-x-fill", withMounts(root, `[{"Type":"volume","Source":"`+volume+`","Target":"/reports"},{"Type":"bind","Source":"`+root+`/out","Target":"/out","ReadOnly":true}]`)},
		"a fill with no mount":          {"replay-x-fill", withMounts(root, `[]`)},
		"a fill of another volume":      {"replay-x-fill", withMounts(root, `[{"Type":"volume","Source":"trade-ide_trade-ide-agent","Target":"/reports"}]`)},
		"a fill of another caller":      {"trade-paper-x-fill", withMounts(root, `[{"Type":"volume","Source":"`+volume+`","Target":"/reports"}]`)},
	}
	for name, item := range creates {
		fake, server, root2 := newResearchProxy(t)
		body := strings.ReplaceAll(strings.ReplaceAll(item[1], volume, volumeOf(root2)), root, root2)
		if code, text := call(t, server, "POST", "/containers/create?name="+item[0], body); code != 403 || len(fake.calls) != 0 {
			t.Errorf("%s: not refused: %d %s, engine saw %v", name, code, text, fake.calls)
		}
	}
	calls := [][2]string{
		{"PUT", "/containers/replay-research-trial-12-native/archive?path=%2Freports"}, // not a fill container
		{"PUT", "/containers/0123abcd/archive?path=%2Freports"},                        // by ID
		{"PUT", "/containers/trade-paper-x-fill/archive?path=%2Freports"},              // another caller's
		{"PUT", "/containers/replay-x-fill/archive?path=%2F"},
		{"PUT", "/containers/replay-x-fill/archive?path=%2Freports%2F..%2Fetc"},
		{"PUT", "/containers/replay-x-fill/archive?path=%2Freports&copyUIDGID=true"},
		{"HEAD", "/containers/replay-x-fill/archive?path=%2Freports&noOverwriteDirNonDir=true"},
		{"GET", "/containers/replay-x-fill/archive?path=%2Freports"}, // a read out of a container
		{"POST", "/containers/replay-x-fill/start"},
		{"DELETE", "/volumes/trade-ide_trade-ide-agent"},
		{"DELETE", "/volumes/" + elsewhere}, // another instance's
		{"DELETE", "/volumes/" + volume + "?force=1"},
		{"POST", "/volumes/create"},
		{"GET", "/volumes"},
		{"POST", "/volumes/prune"},
	}
	for _, item := range calls {
		fake, server, root2 := newResearchProxy(t)
		item[1] = strings.ReplaceAll(item[1], volume, volumeOf(root2))
		fake.name = "/replay-x-fill"
		if code, text := call(t, server, item[0], item[1], ""); code != 403 || len(fake.calls) != 0 {
			t.Errorf("%v not refused: %d %s, engine saw %v", item, code, text, fake.calls)
		}
	}
}

func TestAStartChecksAVolumeAgainAndNeverStartsAFillContainer(t *testing.T) {
	fake, server, root := newResearchProxy(t)
	volume := volumeOf(root)
	fake.name = "/replay-research-trial-12-native"
	fake.mounts = `[{"Type":"volume","Name":"` + volume + `","Source":"/var/lib/docker/volumes/` + volume + `/_data","Destination":"/inputs/market","RW":false}]`
	if code, text := call(t, server, "POST", "/containers/abc/start", ""); code != 200 {
		t.Fatalf("refused a stage reading its inputs volume: %d %s", code, text)
	}
	for name, item := range map[string][2]string{
		"a writable inputs volume":  {"/replay-research-trial-12-native", `[{"Type":"volume","Name":"` + volume + `","Destination":"/inputs/market","RW":true}]`},
		"another volume":            {"/replay-research-trial-12-native", `[{"Type":"volume","Name":"trade-ide_trade-ide-agent","Destination":"/inputs/market","RW":false}]`},
		"another instance's volume": {"/replay-research-trial-12-native", `[{"Type":"volume","Name":"` + volumeOf("/elsewhere") + `","Destination":"/inputs/market","RW":false}]`},
		"a fill container":          {"/replay-research-trial-12-fill", `[{"Type":"volume","Name":"` + volume + `","Destination":"/reports","RW":true}]`},
		"a fill container by name":  {"/replay-research-trial-12-fill", `[]`},
	} {
		fake.name, fake.mounts = item[0], item[1]
		target := "/containers/abc/start"
		if name == "a fill container by name" {
			target = "/containers/replay-research-trial-12-fill/start"
		}
		if code, _ := call(t, server, "POST", target, ""); code != 403 {
			t.Errorf("%s: not refused: %d", name, code)
		}
	}
	if len(fake.calls) != 1 {
		t.Fatalf("a refused start reached the engine: %v", fake.calls)
	}
}
