#import <Cocoa/Cocoa.h>
#include <Python.h>

// Keep Launch Services' application process and embed a private interpreter in it.
int main(int argc, char **argv) {
    @autoreleasepool {
        NSBundle *bundle = NSBundle.mainBundle;
        NSString *resources = bundle.resourcePath;
        NSString *runtime = [resources stringByAppendingPathComponent:@"runtime"];
        setenv("TCL_LIBRARY", [[runtime stringByAppendingPathComponent:@"lib/tcl9.0"] fileSystemRepresentation], 1);
        setenv("TK_LIBRARY", [[runtime stringByAppendingPathComponent:@"lib/tk9.0"] fileSystemRepresentation], 1);

        PyConfig config;
        PyConfig_InitIsolatedConfig(&config);
        config.parse_argv = 0;
        config.site_import = 0;
        config.write_bytecode = 0;
        config.module_search_paths_set = 1;
        PyStatus status = PyConfig_SetBytesArgv(&config, argc, argv);
        if (!PyStatus_Exception(status))
            status = PyConfig_SetBytesString(&config, &config.home, runtime.fileSystemRepresentation);
        if (!PyStatus_Exception(status))
            status = PyConfig_SetBytesString(&config, &config.program_name, bundle.executablePath.fileSystemRepresentation);
        for (NSString *relative in @[@"", @"runtime/lib/python3.12", @"runtime/lib/python3.12/lib-dynload"]) {
            if (PyStatus_Exception(status)) break;
            NSString *path = [resources stringByAppendingPathComponent:relative];
            wchar_t *wide = Py_DecodeLocale(path.fileSystemRepresentation, NULL);
            if (!wide) { status = PyStatus_NoMemory(); break; }
            status = PyWideStringList_Append(&config.module_search_paths, wide);
            PyMem_RawFree(wide);
        }
        if (!PyStatus_Exception(status))
            status = PyConfig_SetString(&config, &config.run_module, L"boustro");
        if (!PyStatus_Exception(status))
            status = Py_InitializeFromConfig(&config);
        PyConfig_Clear(&config);
        if (PyStatus_Exception(status)) Py_ExitStatusException(status);
    }
    return Py_RunMain();
}
