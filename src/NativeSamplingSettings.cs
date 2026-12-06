using System.Reflection;
using System.Reflection.Emit;
using Godot;
using HarmonyLib;
using MegaCrit.Sts2.Core.Modding;

namespace SpireChoiceDelta;

// BaseLib supplies the game's Mod Config menu. Resolve its supported public
// API only when that mod has finished loading; keep BaseLib optional and never
// load a disabled workshop assembly ourselves.
internal static class NativeSamplingSettings
{
    internal const string PropertyName = "抽样数量";
    private static bool _installed, _attempted, _constructing, _fromNative;
    private static object? _config;
    private static MethodInfo? _changed, _save;
    private static event Action? ResetHotkeyUi;

    internal static void Install()
    {
        if (_installed) return;
        _installed = true;
        ModManager.OnModDetected += OnModDetected;
        Entry.Sampling.Changed += OnSamplingChanged;
        TryRegister();
    }

    private static void OnModDetected(Mod mod)
    {
        if (mod.manifest?.id == "BaseLib" && mod.state == ModLoadState.Loaded) TryRegister(mod);
    }

    private static void TryRegister(Mod? detected = null)
    {
        if (_attempted) return;
        var loaded = detected ?? ModManager.Mods.FirstOrDefault(m => m.manifest?.id == "BaseLib" && m.state == ModLoadState.Loaded);
        var assembly = loaded?.assemblies.FirstOrDefault(a => a.GetName().Name == "BaseLib");
        if (assembly is null) return;
        _attempted = true;
        try
        {
            var configBase = assembly.GetType("BaseLib.Config.ModConfig", true)!;
            var registry = assembly.GetType("BaseLib.Config.ModConfigRegistry", true)!;
            var register = registry.GetMethod("Register", new[] { typeof(string), configBase })
                ?? throw new MissingMethodException("BaseLib ModConfigRegistry.Register");
            _changed = configBase.GetMethod("Changed", Type.EmptyTypes)
                ?? throw new MissingMethodException("BaseLib ModConfig.Changed");
            _save = configBase.GetMethods().Single(m => m.Name == "SaveDebounced" && !m.IsGenericMethod &&
                m.GetParameters().Select(p => p.ParameterType).SequenceEqual(new[] { typeof(int) }));
            var type = BuildBaseLibConfigType(assembly,
                () => _constructing ? SamplingConfig.DefaultCount : Entry.Sampling.Count,
                ApplyNativeCount, AddHotkeyControls);

            // BaseLib's constructor captures defaults and reads its .cfg.
            // Keep the existing addon JSON authoritative during migration:
            // capture 16 as reset default and ignore the shadow file's load.
            _constructing = true;
            try { _config = Activator.CreateInstance(type)!; }
            finally { _constructing = false; }
            register.Invoke(null, new[] { "SpireChoiceDelta", _config });
            new Harmony("local.spirechoicedelta.native-settings").Patch(
                configBase.GetMethod("RestoreDefaultsNoConfirm", Type.EmptyTypes)!,
                prefix:new HarmonyMethod(typeof(NativeSamplingSettings),nameof(RestoreDefaults)));
            _save.Invoke(_config, new object[] { 0 });
            ModManager.OnModDetected -= OnModDetected;
            Entry.Log("Registered sampling count, win-rate display and hotkeys in BaseLib's game Mod Config menu.");
        }
        catch (Exception e)
        {
            _config = null;
            Entry.Log("Game Mod Config integration unavailable: " + e.GetBaseException().Message);
        }
    }

    private static void RestoreDefaults(object __instance)
    {
        // Only our config is affected; reset all bindings atomically so a
        // previously swapped pair cannot fail per-field conflict validation.
        if (!ReferenceEquals(__instance, _config)) return;
        Entry.Sampling.ResetHotkeys();
        Entry.Sampling.SetDisplay(WinRateMode.Delta, false);
        ResetHotkeyUi?.Invoke();
    }

    private static void AddHotkeyControls(object parent)
    {
        var container=(Control)parent;
        var section=new VBoxContainer { Name="SpireChoiceDeltaHotkeys",
            SizeFlagsHorizontal=Control.SizeFlags.ExpandFill };
        container.AddChild(section);
        DisplaySettings.Refresh(section,1.5f);
        // Reuse the same commit-on-Enter/blur controls as the settings overlay.
        // BaseLib's normal string editor commits every character, which would
        // otherwise apply partial combinations while they are being entered.
        HotkeySettings.Refresh(section,1.5f);
        void RefreshHotkeys()=>HotkeySettings.Refresh(section,1.5f);
        void ResetUi()=>HotkeySettings.Refresh(section,1.5f,true);
        Entry.Sampling.HotkeysChanged+=RefreshHotkeys;
        ResetHotkeyUi+=ResetUi;
        section.TreeExiting+=()=> {
            Entry.Sampling.HotkeysChanged-=RefreshHotkeys;
            ResetHotkeyUi-=ResetUi;
        };
        // BaseLib builds its navigation before this optional section is added.
        // Include the new fields in that same focus chain.
        _config?.GetType().BaseType?.GetMethod("SetupFocusNeighbors",BindingFlags.NonPublic|BindingFlags.Public|BindingFlags.Static)
            ?.Invoke(null,new object[]{container});
    }

    private static void ApplyNativeCount(int value)
    {
        if (_constructing) return;
        _fromNative = true;
        try { Entry.Sampling.SetCount(value); }
        finally { _fromNative = false; }
        if (_config is not null)
            try { _save!.Invoke(_config, new object[] { 100 }); }
            catch (Exception e) { Entry.Log("Game Mod Config mirror save: " + e.GetBaseException().Message); }
    }

    private static void OnSamplingChanged(int value)
    {
        if (_constructing || _fromNative || _config is null) return;
        try
        {
            // F11 and manual-file reloads use the same live value. Refresh an
            // already-open native slider and keep BaseLib's shadow file current.
            _changed!.Invoke(_config, null);
            _save!.Invoke(_config, new object[] { 100 });
        }
        catch (Exception e) { Entry.Log("Game Mod Config synchronization: " + e.GetBaseException().Message); }
    }

    // A tiny optional derived type is sufficient for BaseLib's standard
    // slider UI. Its static property forwards directly to the addon setting.
    // Exposed internally so tests can validate the installed BaseLib API and
    // callbacks without constructing a Godot-backed configuration instance.
    internal static Type BuildBaseLibConfigType(Assembly assembly, Func<int> read, Action<int> write, Action<object>? afterUi = null)
    {
        var parent = assembly.GetType("BaseLib.Config.SimpleModConfig", true)!;
        var slider = assembly.GetType("BaseLib.Config.ConfigSliderAttribute", true)!;
        var constructor = parent.GetConstructor(BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance,
            null, Type.EmptyTypes, null) ?? throw new MissingMethodException("BaseLib SimpleModConfig constructor");
        var sliderConstructor = slider.GetConstructor(new[] { typeof(double), typeof(double), typeof(double) })
            ?? throw new MissingMethodException("BaseLib ConfigSliderAttribute constructor");
        var module = AssemblyBuilder.DefineDynamicAssembly(new AssemblyName("SpireChoiceDelta.BaseLibBridge"), AssemblyBuilderAccess.Run)
            .DefineDynamicModule("Settings");
        var type = module.DefineType("SpireChoiceDelta.NativeSamplingConfig", TypeAttributes.Public | TypeAttributes.Sealed, parent);
        var reader = type.DefineField("Read", typeof(Func<int>), FieldAttributes.Private | FieldAttributes.Static);
        var writer = type.DefineField("Write", typeof(Action<int>), FieldAttributes.Private | FieldAttributes.Static);
        var uiCallback=type.DefineField("AfterSetup",typeof(Action<object>),FieldAttributes.Private|FieldAttributes.Static);
        var ctor = type.DefineConstructor(MethodAttributes.Public, CallingConventions.Standard, Type.EmptyTypes).GetILGenerator();
        ctor.Emit(OpCodes.Ldarg_0); ctor.Emit(OpCodes.Call, constructor); ctor.Emit(OpCodes.Ret);
        var property = type.DefineProperty(PropertyName, PropertyAttributes.None, typeof(int), null);
        const MethodAttributes access = MethodAttributes.Public | MethodAttributes.Static | MethodAttributes.SpecialName | MethodAttributes.HideBySig;
        var get = type.DefineMethod("get_" + PropertyName, access, typeof(int), Type.EmptyTypes);
        var il = get.GetILGenerator();
        il.Emit(OpCodes.Ldsfld, reader); il.Emit(OpCodes.Callvirt, typeof(Func<int>).GetMethod("Invoke")!); il.Emit(OpCodes.Ret);
        var set = type.DefineMethod("set_" + PropertyName, access, typeof(void), new[] { typeof(int) });
        il = set.GetILGenerator();
        il.Emit(OpCodes.Ldsfld, writer); il.Emit(OpCodes.Ldarg_0); il.Emit(OpCodes.Callvirt, typeof(Action<int>).GetMethod("Invoke")!); il.Emit(OpCodes.Ret);
        property.SetGetMethod(get); property.SetSetMethod(set);
        property.SetCustomAttribute(new CustomAttributeBuilder(
            typeof(System.ComponentModel.DefaultValueAttribute).GetConstructor(new[] { typeof(int) })!,
            new object[] { SamplingConfig.DefaultCount }));
        property.SetCustomAttribute(new CustomAttributeBuilder(sliderConstructor,
            new object[] { (double)SamplingConfig.MinimumCount, (double)SamplingConfig.MaximumCount, 1d },
            new[] { slider.GetProperty("Format")! }, new object[] { "{0:0}" }));
        var baseSetup=parent.GetMethod("SetupConfigUI",new[]{typeof(Control)})!;
        if(!baseSetup.IsVirtual || baseSetup.IsFinal) throw new MissingMethodException("BaseLib SetupConfigUI override");
        var setup=type.DefineMethod("SetupConfigUI",MethodAttributes.Public|MethodAttributes.Virtual|MethodAttributes.HideBySig,
            typeof(void),new[]{typeof(Control)});
        il=setup.GetILGenerator();
        il.Emit(OpCodes.Ldarg_0);il.Emit(OpCodes.Ldarg_1);il.Emit(OpCodes.Call,baseSetup);
        il.Emit(OpCodes.Ldsfld,uiCallback);il.Emit(OpCodes.Ldarg_1);
        il.Emit(OpCodes.Callvirt,typeof(Action<object>).GetMethod("Invoke")!);il.Emit(OpCodes.Ret);
        type.DefineMethodOverride(setup,baseSetup);
        var created = type.CreateType()!;
        created.GetField("Read", BindingFlags.NonPublic | BindingFlags.Static)!.SetValue(null, read);
        created.GetField("Write", BindingFlags.NonPublic | BindingFlags.Static)!.SetValue(null, write);
        created.GetField("AfterSetup",BindingFlags.NonPublic|BindingFlags.Static)!.SetValue(null,afterUi ?? (_=>{}));
        return created;
    }
}
